"""自动化调用与 GUI 共用检查、选择和保存保护，不越过扫描边界或返回正文。"""

import json
from unittest.mock import Mock

import pytest
from docx import Document

from pure_code.function.automation import EMPTY_OUTPUT
from pure_code.function.export_pipeline import NO_CONTENT, REVIEW_CHANGED
from pure_code.function.output_guard import OutputConflictError
from pure_code.information import PureCodePluginInfo
from pure_code.service import PureCodeService


@pytest.fixture
def project(tmp_path, monkeypatch):
    """顺序、扩展、手工解码、私密输入和未知文件并存的项目。"""
    monkeypatch.setattr("pure_code.service.LoggerManager", Mock)
    root = tmp_path / "example"
    root.mkdir()
    files = {
        "main.py": b"x = 42 # demo marker\n\nprint(x)\n",
        "src/extra.PY": 'message = "杭州" # test'.encode("utf-16le"),
        "src/skip.py": b"other = 0", ".env": b"SAMPLE=private_marker",
        "docs/info.txt": b"note_for_test", "vendor/part.py": b"raise RuntimeError",
    }
    for path, data in files.items():
        file = root / path
        file.parent.mkdir(exist_ok=True)
        file.write_bytes(data)
    return PureCodeService(), root, tmp_path / "stored.docx"


def _options():
    return {
        "file_order": [r"SRC\extra.py", "MAIN.py"],
        "exclude_patterns": ["vendor/"], "keep_unmatched": False,
        "file_actions": {"main.py": "original", "src/skip.py": "exclude"},
        "encodings": {"src/extra.py": "utf-16-le"},
        "document": {"software": "Sketch", "version": "1.2", "header": "{project}",
                     "file_titles": False, "page_numbers": True},
    }


def test_check_without_body_or_io_and_commit(project):
    """无正文清单可直接 JSON 回读，正文顺序、空行、选择和版式可复核。"""
    service, root, target = project
    report = service.export_code_document(root, "", preflight_only=True, options=_options())
    assert not target.exists() and report["selected"] == 5 and report["included"] == 2
    assert report["estimate"]["pages"] == 1 and report["estimate"]["nonempty"] == 3
    assert [row["path"] for row in report["files"][:2]] == ["src/extra.PY", "main.py"]
    raw = json.dumps(report, ensure_ascii=False)
    assert json.loads(raw) == report
    assert all(token not in raw for token in ["demo marker", "private_marker", "note_for_test", "杭州"])
    result = service.export_code_document(root, target, options=_options(), revision=report["revision"])
    assert result["file_count"] == 2 and result["output_path"] == str(target)
    assert set(result) == {"output_path", "file_count", "skipped", "unmatched"}
    doc = Document(target)
    assert [p.text for p in doc.paragraphs] == ["Sketch 1.2", 'message = "杭州"', "x = 42 # demo marker", "", "print(x)", ""]
    assert doc.sections[0].header.paragraphs[0].text == "example"
    assert service.projects.last_path() == ""


def test_filter_order_stable_subset_and_explicit_private_choice(project):
    """指定相对路径集合在类型和排除之后生效，只有明确逐文件指定时才放行配置。"""
    service, root, out = project
    options = {"include_files": ["src/skip.py", ".env", "main.py"], "file_actions": {".env": "include"}}
    report = service.export_code_document(root, out, ["", ".PY"], True, options=options, preflight_only=True)
    assert [row["path"] for row in report["files"]] == [".env", "main.py", "src/skip.py"]
    assert report["included"] == 3 and report["files"][0]["issues"] == ["private", "unknown"]
    assert not out.exists()
    service.export_code_document(root, out, ["", "py"], True, options=options, revision=report["revision"])
    assert "SAMPLE=private_marker" in [item.text for item in Document(out).paragraphs]


@pytest.mark.parametrize("what", ["source", "new", "rules", "order", "decisions", "encoding", "patterns"])
def test_stale_halts_before_replacement(project, what):
    """内容、集合、规则或决定变化时不允许使用旧确认换掉已有文件。"""
    service, root, out = project
    opts = _options()
    revision = service.export_code_document(root, "", options=opts, preflight_only=True)["revision"]
    out.write_bytes(b"user version")
    _change(what, service, root, opts)
    for checking in (True, False):
        with pytest.raises(ValueError, match=REVIEW_CHANGED):
            service.export_code_document(root, out, options=opts, revision=revision, preflight_only=checking)
    assert out.read_bytes() == b"user version"


def _change(what, service, root, opts):
    if what == "source":
        (root / "main.py").write_bytes(b"changed=True")
    if what == "new":
        (root / "add.kt").write_bytes(b"val y = 0")
    if what == "rules":
        service.get_rule_store().save_user_rule({"name": "XX", "extensions": ["xx"], "line_comments": ["!"]})
    if what == "order":
        opts["file_order"].reverse()
    if what == "decisions":
        opts["file_actions"].clear()
    if what == "encoding":
        opts["encodings"].clear()
    if what == "patterns":
        opts["exclude_patterns"] = []


@pytest.mark.parametrize("params", [
    {"unknown": True}, {"keep_unmatched": "false"}, {"file_order": ["missing.py"]},
    {"file_order": ["MAIN.py", "main.py"]}, {"include_files": ["../main.py"]},
    {"include_files": ["./main.py"]}, {"include_files": [r"C:\example\main.py"]},
    {"include_files": ["main.py:data"]}, {"include_files": ["src//skip.py"]}, {"include_files": "main.py"},
    {"include_files": [42]}, {"include_files": [None]}, {"exclude_patterns": ["../x"]},
    {"exclude_patterns": ["src/"], "file_order": ["src/skip.py"]},
    {"include_files": ["main.py"], "encodings": {"src/extra.py": "utf-8"}},
    {"file_actions": {"main.py": "yes"}}, {"file_actions": {"main.py": "auto", "MAIN.py": "original"}},
    {"file_actions": {"main.py": None}}, {"file_actions": []}, {"encodings": {"main.py": "unknown"}},
    {"document": {"font_size": False}}, {"document": {"line_spacing": 0}},
    {"document": {"font": "invalid\nname"}}, {"document": {"no_such_key": True}}, "bad", [], 5,
])
def test_options_strict_and_output_untouched(project, params):
    """无效调用不应悄悄退回默认并扩大导出范围。"""
    service, root, out = project
    out.write_bytes(b"keep")
    with pytest.raises(ValueError):
        service.export_code_document(root, out, options=params)
    assert out.read_bytes() == b"keep"


@pytest.mark.parametrize("params", [
    {"preflight_only": 1}, {"remove_blank_lines": "true"}, {"revision": False},
    {"extensions": "py"}, {"extensions": [1]}, {"extensions": {"py": True}},
])
def test_invalid_parameter_types(project, params):
    """不把任意真值当作已经确认的选项。"""
    service, root, out = project
    with pytest.raises(ValueError):
        service.export_code_document(root, out, **params)
    assert not out.exists()


def test_empty_report_has_zero_counts_and_no_save(project):
    """空检查允许诊断，实际写入仍要求输出路径和非空正文。"""
    service, root, out = project
    report = service.export_code_document(root, "", [], preflight_only=True)
    assert not report["selected"] and not report["included"] and not report["files"]
    assert not report["estimate"]["pages"]
    with pytest.raises(ValueError, match=EMPTY_OUTPUT):
        service.export_code_document(root, "")
    with pytest.raises(ValueError, match=NO_CONTENT):
        service.export_code_document(root, out, options={"include_files": []})
    assert not out.exists()


def test_check_target_conflict_and_legacy_defaults(project):
    """指定检查目标时也拒绝覆盖输入，默认调用仍能执行。"""
    service, root, out = project
    with pytest.raises(OutputConflictError):
        service.export_code_document(root, root / "main.py", preflight_only=True)
    result = service.export_code_document(str(root), str(out), ["py"])
    assert result["file_count"] == 3
    assert "" in [item.text for item in Document(out).paragraphs]
    params = PureCodePluginInfo().service_api["export_code_document"]["parameters"]
    assert {key for key, spec in params.items() if spec["required"]} == {"project_dir", "output_path"}
    assert params["preflight_only"]["default"] is False and params["options"]["default"] is None
