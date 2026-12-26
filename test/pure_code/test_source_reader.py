"""项目范围、编码、预算和路径级配置提示回归。"""

import codecs
from pathlib import Path

import pytest

from pure_code.function.project_scanner import ProjectScanner
from pure_code.function.source_reader import Issue, decode, is_private, read_source


@pytest.mark.parametrize("encoding", ["utf-8-sig", "gb18030", "utf-16", "utf-32"])
def test_decode_bom_and_fallback(encoding):
    """不保留开头 BOM，统一 CRLF 和 CR，保留文本内的字符。"""
    raw = "正文\r\n换行\r".encode(encoding)
    source = decode(raw, Path("a.py"))
    assert source.text == "正文\n换行\n"
    assert source.encoding == encoding and source.issue is None
    assert source.size == len(raw) and "正文" not in repr(source)


@pytest.mark.parametrize("name,raw,reason", [
    ("data.bin", b"code\x00", Issue.BINARY),
    ("old.docx", b"PK\x03\x04", Issue.DOCUMENT),
    ("old.pdf", b"%PDF-1", Issue.DOCUMENT),
    ("file.py", b"bad\x0bxml", Issue.CONTROL),
    ("image", b"\x89PNG", Issue.BINARY),
    ("a.py", b"\xff\xff\xff", Issue.DECODE),
    ("a.py", codecs.BOM_UTF16_BE + b"x", Issue.DECODE),
])
def test_unsafe_inputs(name, raw, reason):
    """无法供 Word 使用的字节不交给 XML 写入器。"""
    source = decode(raw, Path(name))
    assert source.issue == reason and not source.text


def test_manual_encoding_and_bom():
    """无 BOM 的 UTF-16 可手动选择，BOM 存在时按文件声明。"""
    path = Path("text.txt")
    raw = "answer".encode("utf-16-le")
    assert decode(raw, path).issue is Issue.BINARY
    assert decode(raw, path, "utf-16-le").text == "answer"
    assert decode(codecs.BOM_UTF16_LE + raw, path, "big5").text == "answer"
    with pytest.raises(ValueError):
        decode(raw, path, "bogus")


def test_paths_and_read_limits(tmp_path, monkeypatch):
    """拒绝越界和超限，不写入源文件。"""
    root = tmp_path.resolve()
    sample = root / "hello.py"
    sample.write_bytes(b"12345")
    for invalid in ("../sample.py", str(sample), "hello.py:extra"):
        assert read_source(root, invalid).issue is Issue.OUTSIDE
    assert read_source(root, "missing.py").issue is Issue.UNREADABLE
    assert read_source(root, "hello.py", budget=4).issue is Issue.BUDGET
    assert read_source(root, "hello.py", budget=5).text == "12345"
    monkeypatch.setattr("pure_code.function.source_reader.MAX_FILE_BYTES", 4)
    assert read_source(root, "hello.py").issue is Issue.LARGE
    assert sample.read_bytes() == b"12345"


@pytest.mark.parametrize("name", [".env", ".Env.LOCAL", "id_rsa", "local.config", "app/key.pem", ".aws/auth"])
def test_private_paths(name):
    """常见配置和密钥按路径标记，普通模块仅因文件名含 config 不被误判。"""
    assert is_private(Path(name))
    assert not is_private(Path("src/config_parser.py"))


def test_scan_windows_and_extension_aliases(tmp_path):
    """大小写目录排除与无后缀、带点和不带点筛选。"""
    for skipped in (".GIT", ".pytest_cache", "NODE_MODULES"):
        (tmp_path / skipped).mkdir()
        (tmp_path / skipped / "hidden.py").touch()
    for name in ("a.PY", "LICENSE", "b.py", "c.rs"):
        (tmp_path / name).touch()
    scanner = ProjectScanner()
    files = scanner.scan(tmp_path).files
    assert files == ["a.PY", "b.py", "c.rs", "LICENSE"]
    assert scanner.filter_by_extensions(files, {"py", ""}) == ["a.PY", "b.py", "LICENSE"]
    assert scanner.filter_by_extensions(files, {".PY"}) == ["a.PY", "b.py"]
