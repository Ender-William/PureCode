"""固定版式页面的选择与交付。仅接收本次由 Word 产生、经验证的 PDF。"""

from dataclasses import dataclass, field
from functools import partial
from io import BytesIO
from pathlib import Path
from typing import BinaryIO

from pypdf import PdfReader, PdfWriter
from pypdf.errors import PyPdfError

from utils.i_logger import ILogger

from .atomic_output import publish
from .operation import checkpoint
from .output_guard import PDF_SUFFIX, OutputTarget

DEFAULT_EDGE_PAGES = 30
INVALID_PDF = "Word 的分页结果不完整，请重试预览。"
BAD_RANGE = "请选择至少一页，且首尾页数不能超过总页数。"
# 截取部分页面时不能让目录链接、批注或结构树把未选的内容一并带入交付件。
NON_PAGE_CONTENT = ("/Annots", "/B", "/StructParents", "/AA")


@dataclass(frozen=True, slots=True)
class PageRange:
    """首尾分别从第 1 页和最后一页计算，连续或重叠时只返回一次。"""

    first: int
    last: int

    def indices(self, total: int) -> tuple[int, ...]:
        """返回按文档顺序排列的零基页号。无效选择抛出 ValueError。"""
        if any(type(n) is not int or not 0 <= n <= total for n in (self.first, self.last)):
            raise ValueError(BAD_RANGE)
        if not self.first and not self.last:
            raise ValueError(BAD_RANGE)
        tail = max(self.first, total - self.last)
        return (*range(self.first), *range(tail, total))


def _verify_pdf(stream: BinaryIO, expected: int) -> None:
    """对照 Word 的页数回读结果，不能打开或页数不符时抛出 OSError。"""
    stream.seek(0)
    try:
        with PdfReader(stream) as reader:
            if not expected or len(reader.pages) != expected:
                raise OSError(INVALID_PDF)
    except (PyPdfError, ValueError, KeyError, IndexError) as exc:
        raise OSError(INVALID_PDF) from exc


@dataclass(frozen=True, slots=True)
class PagePreview:
    """本次检查的固定版式快照，正文不进入 repr 或宿主任务 JSON。"""

    pdf: bytes = field(repr=False)
    total: int

    @classmethod
    def verified(cls, content: bytes, count: int) -> "PagePreview":
        """仅在 PDF 可读且与 Word 分页一致时返回快照。"""
        _verify_pdf(BytesIO(content), count)
        return cls(content, count)

    def save(self, root: str | Path, files: list[str], output: str | Path,
             selection: PageRange, logger: ILogger | None = None) -> dict:
        """写入当前预览中选定的页面，遇到输入冲突或校验失败时保留原目标。"""
        target = OutputTarget.inspect(output)
        target.check_inputs(Path(root), files, PDF_SUFFIX)
        pages = selection.indices(self.total)
        publish(target, partial(self._write, pages), partial(_verify_pdf, expected=len(pages)), logger)
        return {"output_path": str(output), "pages": len(pages), "total": self.total}

    def _write(self, pages: tuple[int, ...], stream: BinaryIO) -> None:
        """整份原样保存。部分页面保留文字、矢量内容和原页码，不重新排版。"""
        checkpoint()
        if len(pages) == self.total:
            stream.write(self.pdf)
            return
        with PdfReader(BytesIO(self.pdf)) as reader, PdfWriter() as writer:
            for index in pages:
                checkpoint()
                writer.add_page(reader.pages[index], excluded_keys=NON_PAGE_CONTENT)
            writer.write(stream)
