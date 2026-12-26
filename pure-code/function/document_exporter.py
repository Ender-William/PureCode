"""
PureCode docx 导出适配器

以适配器模式封装 python-docx，对上仅暴露「项目名 + 有序文件块列表」的
纯粹导出接口，隔离第三方库细节，便于未来扩展其他导出格式。
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from docx import Document
from docx.oxml.ns import qn
from docx.shared import Cm, Pt

from utils.i_logger import ILogger

from .atomic_output import save_atomically
from .operation import checkpoint
from .output_guard import OutputConflictError, OutputTarget

# ===== 排版常量 =====
CODE_FONT_NAME = "Consolas"
CODE_FONT_SIZE_PT = 10
TITLE_FONT_SIZE_PT = 12
PAGE_WIDTH_CM = 21.0   # A4 纵向
PAGE_HEIGHT_CM = 29.7
PAGE_MARGIN_CM = 2.54

# 写入进度回调签名：(已写入文件块索引（0 基）, 总块数)
WriteProgressCallback = Callable[[int, int], None]


@dataclass
class FileBlock:
    """单个文件的导出块：相对路径标题 + 已剥离注释的代码文本"""

    relative_path: str
    code: str


class DocxExporter:
    """docx 文档导出器（python-docx 适配器）"""

    def __init__(self, logger: ILogger | None = None) -> None:
        """日志器用于暂存清理异常的独立告警。"""
        self._logger = logger

    def write(
        self, output_path: str | Path, project_name: str, file_blocks: list[FileBlock],
        progress: WriteProgressCallback | None = None,
    ) -> None:
        """按有序文件块生成文档。目标冲突、取消或写入失败时中止，不替换原文件。"""
        target = OutputTarget.inspect(output_path)
        target.check_type()
        if target.original is not None and not any(block.code.strip() for block in file_blocks):
            raise OutputConflictError(OutputConflictError.EMPTY)
        document = Document()
        self._setup_page(document)
        document.add_heading(project_name, level=0)
        total = len(file_blocks)
        for index, block in enumerate(file_blocks):
            if progress is not None:
                progress(index, total)
            checkpoint()
            self._append_file_block(document, block)
        save_atomically(document, target, self._logger)

    def _setup_page(self, document: Document) -> None:
        """设置 A4 页面尺寸与页边距"""
        section = document.sections[0]
        section.page_width = Cm(PAGE_WIDTH_CM)
        section.page_height = Cm(PAGE_HEIGHT_CM)
        section.left_margin = Cm(PAGE_MARGIN_CM)
        section.right_margin = Cm(PAGE_MARGIN_CM)
        section.top_margin = Cm(PAGE_MARGIN_CM)
        section.bottom_margin = Cm(PAGE_MARGIN_CM)

    def _append_file_block(self, document: Document, block: FileBlock) -> None:
        """追加单文件块：相对路径标题段 + 逐行代码段"""
        heading = document.add_heading("", level=1)
        title_run = heading.add_run(block.relative_path)
        title_run.font.size = Pt(TITLE_FONT_SIZE_PT)
        for line in block.code.split("\n"):
            checkpoint()
            self._append_code_line(document, line)

    def _append_code_line(self, document: Document, line: str) -> None:
        """追加单行代码段：等宽字体、零段间距（空行以空段保留）"""
        paragraph = document.add_paragraph()
        paragraph.paragraph_format.space_before = Pt(0)
        paragraph.paragraph_format.space_after = Pt(0)
        run = paragraph.add_run(line)
        run.font.name = CODE_FONT_NAME
        run.font.size = Pt(CODE_FONT_SIZE_PT)
        # python-docx 的 font.name 仅设置西文字体，需单独设置 eastAsia
        # 保证代码中的中文字符同样使用等宽字体
        run.font.element.rPr.rFonts.set(qn("w:eastAsia"), CODE_FONT_NAME)
