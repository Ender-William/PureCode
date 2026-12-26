"""检查清单、按文件确认及检查后变动的端到端验证。"""

import json
from unittest.mock import Mock

import pytest
from docx import Document

from pure_code.function.export_pipeline import NO_CONTENT, REVIEW_CHANGED
from pure_code.function.manifest import Action, Choice, ReviewOptions, line_count
from pure_code.function.source_reader import Issue
from pure_code.service import PureCodeService


@pytest.fixture
def api(monkeypatch):
    """纯业务入口使用内存规则和独立日志器。"""
    monkeypatch.setattr("pure_code.service.LoggerManager", Mock)
    return PureCodeService()


@pytest.fixture
def project(tmp_path):
    """混合内容包括敏感配置、未知后缀、损坏文件和纯注释。"""
    root = tmp_path / "demo"
    root.mkdir()
    (root / "main.py").write_bytes('"""doc"""\r\nx = 7 # secret\r\n'.encode("utf-8-sig"))
    (root / "gb.py").write_bytes("变量 = 8\n".encode("gbk"))
    (root / "extra.unknown").write_bytes(b"untouched")
    (root / ".env").write_bytes(b"sample-sensitive-value")
    (root / "broken.bin").write_bytes(b"hello\0world")
    (root / "blank.py").write_bytes(b"# just comments")
    (root / "old.docx").write_bytes(b"PK\x03\x04")
    return root


def test_metadata_and_output_agree(api, project, tmp_path):
    """元数据不带正文，计数与写入的实际段落一致。"""
    files = api.scan_project(project).files
    report = api.review_files(project, files, ReviewOptions())
    metadata = report.describe()
    assert "sample-sensitive-value" not in json.dumps(metadata) + repr(report) + str(api._logger.mock_calls)
    assert [e["path"] for e in metadata["files"]] == files
    assert report.summary() == {"selected": 7, "readable": 5, "included": 3, "skipped": 4,
                                "flagged": 5, "lines": 3}
    assert [(e.language, e.source.encoding) for e in report.entries if e.language and e.included] == [
        ("Python", "gb18030"), ("Python", "utf-8-sig")]
    target = tmp_path / "out.docx"
    result = api.run_export(project, files, target, revision=report.revision)
    assert result["file_count"] == 3 and result["skipped"] == [".env", "blank.py", "broken.bin", "old.docx"]
    assert result["unmatched"] == [".env", "extra.unknown"]
    assert [p.text for p in Document(target).paragraphs] == [
        "demo", "extra.unknown", "untouched", "gb.py", "变量 = 8", "main.py", "x = 7"]


def test_manual_decisions(api, project, tmp_path):
    """明确纳入、保留原文和排除，不覆盖硬性读取故障。"""
    files = [".env", "main.py", "gb.py", "broken.bin", "extra.unknown"]
    options = ReviewOptions(False, True, {
        ".env": Choice(Action.INCLUDE), "main.py": Choice(Action.ORIGINAL),
        "gb.py": Choice(Action.EXCLUDE), "broken.bin": Choice(Action.ORIGINAL),
    })
    report = api.review_files(project, files, options)
    assert report.entries[3].issues == (Issue.BINARY,)
    assert [b.relative_path for b in report.blocks()] == [".env", "main.py"]
    target = tmp_path / "out.docx"
    api.run_export(project, files, target, revision=report.revision, options=options)
    content = [p.text for p in Document(target).paragraphs]
    assert '"""doc"""' in content and "x = 7 # secret" in content
    assert "sample-sensitive-value" in content and "untouched" not in content


@pytest.mark.parametrize("change", ["code", "comment", "rule", "choice", "order", "missing"])
def test_recheck_before_write(api, project, tmp_path, change):
    """即使净化结果相同，未经复核的变更也不可覆盖原输出。"""
    files = ["main.py", "gb.py"]
    options = ReviewOptions()
    report = api.review_files(project, files, options)
    target = tmp_path / "out.docx"
    target.write_bytes(b"old")
    _change_project(api, project, files, options, change)
    with pytest.raises(ValueError, match=REVIEW_CHANGED):
        api.run_export(project, files, target, options=options, revision=report.revision)
    assert target.read_bytes() == b"old"


def _change_project(api, root, files, options, change):
    """构造互相独立的失效条件。"""
    if change == "code":
        (root / "main.py").write_bytes(b"x = 8")
    if change == "comment":
        (root / "main.py").write_bytes(b"x = 7 # new")
    if change == "rule":
        api.get_rule_store().save_user_rule({"name": "Demo", "extensions": ["ex"], "line_comments": ["!"]})
    if change == "choice":
        options.choices["main.py"] = Choice(Action.ORIGINAL)
    if change == "order":
        files.reverse()
    if change == "missing":
        (root / "gb.py").unlink()


@pytest.mark.parametrize("extensions", [[], ["missing"], [""], ["bin"], ["DOCX"]])
def test_api_no_empty_success(api, project, tmp_path, extensions):
    """无主体内容时不创建文档。"""
    output = tmp_path / "new.docx"
    with pytest.raises(ValueError, match=NO_CONTENT):
        api.export_code_document(str(project), str(output), extensions)
    assert not output.exists()


def test_manual_decode_and_budget(api, project, monkeypatch):
    """预算逐文件生效，手工排除不会消耗该项的读取额度。"""
    (project / "demo.py").write_bytes("y = 5".encode("utf-16-be"))
    names = ["main.py", "demo.py"]
    options = ReviewOptions(choices={"demo.py": Choice(encoding="utf-16-be")})
    assert api.review_files(project, names, options).entries[-1].code == "y = 5"
    monkeypatch.setattr("pure_code.function.preflight.MAX_BATCH_BYTES", (project / names[0]).stat().st_size)
    assert api.review_files(project, names, options).entries[-1].issues == (Issue.BUDGET,)
    options.choices["main.py"] = Choice(Action.EXCLUDE)
    assert api.review_files(project, names, options).entries[-1].included


@pytest.mark.parametrize("text,expected", [("", 0), ("\n", 1), ("a\nb", 2), ("a\nb\n", 2)])
def test_physical_lines(text, expected):
    """末尾单个换行只结束当前行。"""
    assert line_count(text) == expected
