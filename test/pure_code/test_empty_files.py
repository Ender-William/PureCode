"""验证原始空文件、处理后无正文、无法读取和正常源码四类路径。"""

import codecs
import json
import stat
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest
from docx import Document

from pure_code.function.export_pipeline import NO_CONTENT, REVIEW_CHANGED
from pure_code.function.manifest import Action, Choice, ReviewOptions
from pure_code.function.output_guard import OutputConflictError
from pure_code.function.project_scanner import ProjectScanner
from pure_code.function.source_reader import EmptyKind, Issue, decode
from pure_code.service import PureCodeService


@pytest.fixture
def api(monkeypatch):
    """通过实际插件接口处理临时项目，日志仅保存在内存中。"""
    monkeypatch.setattr("pure_code.service.LoggerManager", Mock)
    return PureCodeService()


@pytest.mark.parametrize("mark,encoding", [
    (codecs.BOM_UTF8, "utf-8-sig"), (codecs.BOM_UTF16_LE, "utf-16"),
    (codecs.BOM_UTF16_BE, "utf-16"), (codecs.BOM_UTF32_LE, "utf-32"),
    (codecs.BOM_UTF32_BE, "utf-32"),
])
def test_only_bom(mark, encoding):
    """只有编码标记时区分零字节和 BOM，优先于手动编码。"""
    source = decode(mark, Path("note.py"), "big5")
    assert source.empty_kind is EmptyKind.BOM_ONLY and source.encoding == encoding
    assert source.size == len(mark) and source.text == "" and source.issue is None


@pytest.mark.parametrize("data,kind,issue", [
    (b"", EmptyKind.ZERO_BYTES, None),
    ("　\t \r\n\u00a0".encode(), EmptyKind.WHITESPACE, None),
    ("\n\t".encode("utf-32"), EmptyKind.WHITESPACE, None),
    (codecs.BOM_UTF8 + b"0", None, None),
    (b" \n# comment", None, None),
    (b"\x0b", None, Issue.CONTROL),
    (b"\x00", None, Issue.BINARY),
    (codecs.BOM_UTF16_BE + b"\x20", None, Issue.DECODE),
    (b"PK\x03\x04", None, Issue.BINARY),
])
def test_decode_before_classifying(data, kind, issue):
    """不把错误、有效数字或注释当成空源文件。"""
    source = decode(data, Path("a.py"))
    assert source.issue is issue and source.empty_kind is kind


def test_scan_uses_regular_file_metadata_only(api, tmp_path):
    """打开目录时依靠扫描已有的元信息，不读取正文或改变选择范围。"""
    (tmp_path / "placeholder.py").touch()
    (tmp_path / "space.py").write_bytes(b"\r\n")
    (tmp_path / "init.py").write_bytes(b"value = 0")
    with patch.object(Path, "open", side_effect=AssertionError("扫描不应读取正文")):
        scan = ProjectScanner().scan(tmp_path, track_changes=True)
    assert scan.files == ["init.py", "placeholder.py", "space.py"]
    assert scan.zero_byte_paths == {"placeholder.py"}
    assert api.scan_project(tmp_path).zero_byte_paths == scan.zero_byte_paths
    assert not ProjectScanner().scan(tmp_path).zero_byte_paths


@pytest.mark.parametrize("mode", [stat.S_IFLNK, stat.S_IFDIR, stat.S_IFIFO])
def test_no_zero_size_hint_on_special_files(mode):
    """非普通文件和元数据获取失败均无可靠的零字节标记。"""
    path = Mock(spec=Path)
    path.lstat.return_value = SimpleNamespace(st_mode=mode, st_size=0, st_mtime_ns=0)
    assert ProjectScanner()._stamp(path) == ""
    path.lstat.side_effect = PermissionError("stat")
    assert ProjectScanner()._stamp(path) == ""


@pytest.mark.parametrize("action", [Action.AUTO, Action.INCLUDE, Action.ORIGINAL])
@pytest.mark.parametrize("remove_blank", [False, True])
def test_empty_always_skipped_with_no_parser_pass(api, tmp_path, action, remove_blank):
    """手动决定不能产生空标题，空行开关只改变候选正文行数。"""
    data = {"zero.py": b"", "mark.py": codecs.BOM_UTF8, "spaces.py": b"\t\r\n \r"}
    for name, raw in data.items():
        (tmp_path / name).write_bytes(raw)
    choices = {name: Choice(action) for name in data}
    with patch.object(api._pipeline._stripper, "process", side_effect=AssertionError("不应解析空文件")):
        report = api.review_files(tmp_path, list(data), ReviewOptions(True, remove_blank, choices))
    assert report.empty_files == 3 and not report.blocks()
    assert report.summary()["readable"] == 3 and report.summary()["lines"] == 0
    assert all(row.is_empty_file and Issue.EMPTY in row.issues for row in report.entries)
    assert [row.empty_kind for row in report.entries] == [
        EmptyKind.ZERO_BYTES, EmptyKind.BOM_ONLY, EmptyKind.WHITESPACE]
    blank = report.entries[-1].describe()
    assert blank["before"] == 2
    assert blank["after"] == (0 if remove_blank and action != Action.ORIGINAL else 2)


def test_empty_after_cleaning_can_recover_original(api, tmp_path):
    """纯注释、文档字符串可保留原文，处理后无正文不计入空文件。"""
    files = {"note.py": b"# intro", "about.py": b'"""info"""', "about.js": b"/* intro */"}
    for name, data in files.items():
        (tmp_path / name).write_bytes(data)
    report = api.review_files(tmp_path, list(files), ReviewOptions())
    assert report.empty_files == 0 and not report.blocks()
    assert all(row.empty_kind is EmptyKind.AFTER_CLEANUP and Issue.EMPTY in row.issues for row in report.entries)
    options = ReviewOptions(choices={name: Choice(Action.ORIGINAL) for name in files})
    restored = api.review_files(tmp_path, list(files), options)
    assert all(row.empty_kind is None and row.included for row in restored.entries)
    assert [row.code.encode() for row in restored.entries] == list(files.values())


def test_not_read_is_not_empty(api, tmp_path, monkeypatch):
    """主动排除、越界、缺失以及预算不足时，保留原错误。零字节无需预算。"""
    names = ["manual.py", "../other.py", "missing.py", "budget.py", "empty.py"]
    (tmp_path / "manual.py").touch()
    (tmp_path / "budget.py").write_bytes(b" ")
    (tmp_path / "empty.py").touch()
    monkeypatch.setattr("pure_code.function.preflight.MAX_BATCH_BYTES", 0)
    opts = ReviewOptions(choices={"manual.py": Choice(Action.EXCLUDE)})
    report = api.review_files(tmp_path, names, opts)
    assert [item.issues[0] for item in report.entries] == [
        Issue.EXCLUDED, Issue.OUTSIDE, Issue.UNREADABLE, Issue.BUDGET, Issue.EMPTY]
    assert report.empty_files == 1 and report.summary()["readable"] == 1
    assert all(row.empty_kind is None for row in report.entries[:-1])


def test_automation_and_saved_docx(api, tmp_path):
    """同一份清单准确报告空源、风险和空结果，实际输出只含有效文件。"""
    root, out = tmp_path / "demo", tmp_path / "report.docx"
    root.mkdir()
    samples = {".env": b"", "comment.py": b"# internal", "code.py": b"n = 0", "space.py": b"\t "}
    for path, raw in samples.items():
        (root / path).write_bytes(raw)
    report = api.export_code_document(root, "", preflight_only=True)
    assert report["empty_files"] == 2 and report["skipped"] == 3 and report["included"] == 1
    rows = {row["path"]: row for row in report["files"]}
    assert rows[".env"]["issues"] == ["private", "unknown", "empty"]
    assert {name: row["empty_kind"] for name, row in rows.items()} == {
        ".env": "zero_bytes", "comment.py": "after_cleanup", "code.py": None, "space.py": "whitespace"}
    assert "internal" not in json.dumps(report) and "internal" not in str(api._logger.mock_calls)
    result = api.export_code_document(root, out, revision=report["revision"])
    assert set(result) == {"output_path", "file_count", "skipped", "unmatched"}
    assert result["skipped"] == [".env", "comment.py", "space.py"]
    assert [p.text for p in Document(out).paragraphs] == ["demo", "code.py", "n = 0"]
    assert all((root / name).read_bytes() == raw for name, raw in samples.items())


def test_all_empty_and_recheck_preserve_old_output(api, tmp_path):
    """全空不新建或覆盖，变为有效源码须重新确认。"""
    root, target = tmp_path / "project", tmp_path / "old.docx"
    root.mkdir()
    file = root / "module.py"
    file.touch()
    first = api.export_code_document(root, "", preflight_only=True)
    assert first["empty_files"] == 1 and first["estimate"]["pages"] == 0
    with pytest.raises(ValueError, match=NO_CONTENT):
        api.export_code_document(root, target)
    assert not target.exists()
    target.write_bytes(b"previous")
    with pytest.raises(OutputConflictError, match=OutputConflictError.EMPTY):
        api.export_code_document(root, target)
    file.write_bytes(b"v = 1")
    with pytest.raises(ValueError, match=REVIEW_CHANGED):
        api.export_code_document(root, target, revision=first["revision"])
    assert target.read_bytes() == b"previous"
    fresh = api.export_code_document(root, "", preflight_only=True)
    assert fresh["empty_files"] == 0 and fresh["included"] == 1
