"""不依赖 Office，用可辨识的不同纸宽验证页序、原子提交与保护。"""

import os
from io import BytesIO
from unittest.mock import Mock, patch

import pytest
from pypdf import PdfReader, PdfWriter
from pypdf.annotations import Link

from core.task.cancellation import TaskCancelled

from pure_code.function import page_selection
from pure_code.function.output_guard import OutputConflictError
from pure_code.function.page_selection import INVALID_PDF, PagePreview, PageRange


@pytest.fixture
def proof():
    """每页宽度唯一，首页含跨页链接，模拟 Word 目录。"""
    stream = BytesIO()
    with PdfWriter() as writer:
        for number in range(1, 6):
            writer.add_blank_page(width=number, height=10)
        writer.add_outline_item(title="do not copy", page_number=2)
        writer.add_annotation(0, Link(rect=(0, 0, 1, 1), target_page_index=2))
        writer.write(stream)
    return PagePreview.verified(stream.getvalue(), 5)


@pytest.mark.parametrize("first,last,order", [
    (1, 2, [1, 4, 5]), (0, 2, [4, 5]), (2, 0, [1, 2]), (3, 2, [1, 2, 3, 4, 5]),
    (4, 4, [1, 2, 3, 4, 5]), (5, 5, [1, 2, 3, 4, 5]),
])
def test_selection_order(proof, tmp_path, first, last, order):
    """首尾、单侧、刚好相接和重叠时页数和顺序正确，无额外页面引用。"""
    out = tmp_path / "result.PDF"
    out.write_bytes(b"previous")
    result = proof.save(tmp_path, [], out, PageRange(first, last))
    assert result == {"output_path": str(out), "pages": len(order), "total": 5}
    with PdfReader(out) as selected:
        assert [page.mediabox.width for page in selected.pages] == order
        if len(order) < proof.total:
            assert not selected.outline and not any(page.annotations for page in selected.pages)
        else:
            assert out.read_bytes() == proof.pdf
    assert not list(tmp_path.glob(".pure-code-*"))


@pytest.mark.parametrize("first,last", [(0, 0), (-1, 1), (1, 6), (6, 0), (1.5, 1), (True, 0)])
def test_invalid_page_range(proof, tmp_path, first, last):
    """无效范围不能覆盖旧文件。"""
    out = tmp_path / "result.pdf"
    out.write_bytes(b"previous")
    with pytest.raises(ValueError):
        proof.save(tmp_path, [], out, PageRange(first, last))
    assert out.read_bytes() == b"previous"


@pytest.mark.parametrize("kind", ["wrong", "uncreated", "folder", "source", "hardlink"])
def test_reject_invalid_destination(proof, tmp_path, kind):
    """拒绝文件别名、非 PDF 目标和目录。"""
    source = tmp_path / "source.py"
    source.write_bytes(b"original")
    target = tmp_path / "output.pdf"
    if kind == "hardlink":
        os.link(source, target)
    if kind == "folder":
        target.mkdir()
    if kind == "source":
        target = source
    if kind in {"wrong", "uncreated"}:
        target = tmp_path / "output.docx"
    if kind == "wrong":
        target.touch()
    with pytest.raises(OutputConflictError):
        proof.save(tmp_path, [source.name], target, PageRange(1, 1))
    assert source.read_bytes() == b"original"


@pytest.mark.parametrize("issue", ["corrupt", "count", "cancel", "changed", "locked"])
def test_pdf_failure_keeps_old_result(proof, tmp_path, issue):
    """提交前截断、错误页数、取消、冲突与替换失败都不先删旧件。"""
    out = tmp_path / "result.pdf"
    out.write_bytes(b"previous")
    if issue == "corrupt":
        proof = PagePreview(b"not pdf", 5)
    if issue == "count":
        proof = PagePreview(proof.pdf, 6)
    if issue == "changed":
        hook = patch.object(page_selection, "_verify_pdf", side_effect=lambda *_a, **_kw: out.write_bytes(b"changed"))
    elif issue == "locked":
        hook = patch("pure_code.function.atomic_output.os.replace", side_effect=PermissionError)
    else:
        hook = patch.object(page_selection, "checkpoint", side_effect=TaskCancelled if issue == "cancel" else None)
    with hook, pytest.raises((OSError, OutputConflictError, TaskCancelled)):
        proof.save(tmp_path, [], out, PageRange(proof.total, 0), Mock())
    assert out.read_bytes() == (b"changed" if issue == "changed" else b"previous")
    assert not list(tmp_path.glob(".pure-code-*"))


def test_preview_rejects_incomplete_result(proof):
    """以 Word 返回的真实页数作为核对值。"""
    for raw, count in [(proof.pdf, 1), (b"", 0), (b"broken", 3)]:
        with pytest.raises(OSError, match=INVALID_PDF):
            PagePreview.verified(raw, count)
    assert "PDF-" not in repr(proof)
