"""可编辑 DOCX 生成器。清单按顺序写入，校验完整后才替换目标。"""

from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from docx import Document

from utils.i_logger import ILogger

from .atomic_output import save_atomically
from .document_options import CODE_FONT_NAME, CODE_FONT_SIZE_PT, DocumentOptions
from .operation import checkpoint
from .output_guard import OutputConflictError, OutputTarget
from .word_format import WordFormat

WriteProgressCallback = Callable[[int, int], None]


@dataclass
class FileBlock:
    """单个文件的导出块，存放相对路径和最终确认的代码。"""

    relative_path: str
    code: str


class DocxExporter:
    """以不可变参数对象控制版式，适配 python-docx 并保护同名输出。"""

    def __init__(self, logger: ILogger | None = None) -> None:
        self._logger = logger

    def write(
        self, output_path: str | Path, project_name: str, file_blocks: list[FileBlock],
        progress: WriteProgressCallback | None = None, *, options: DocumentOptions | None = None,
        target: OutputTarget | None = None,
    ) -> None:
        """按文件块创建文档。目标冲突、取消或写入失败时中止，不替换原文件。"""
        destination = target or OutputTarget.inspect(output_path)
        destination.check_type()
        if destination.original is not None and not any(block.code.strip() for block in file_blocks):
            raise OutputConflictError(OutputConflictError.EMPTY)
        layout = WordFormat(options or DocumentOptions(), project_name)
        document = Document()
        layout.setup(document, [block.relative_path for block in file_blocks])
        for index, block in enumerate(file_blocks):
            if progress is not None:
                progress(index, len(file_blocks))
            checkpoint()
            self._append_file_block(document, block, layout, index + 1)
        save_atomically(document, destination, self._logger)

    def _append_file_block(self, document, block: FileBlock, layout: WordFormat, index: int) -> None:
        """隐藏标题时将目录锚点放在正文首段。"""
        layout.start_file(document, index, block.relative_path)
        for row, line in enumerate(block.code.split("\n")):
            checkpoint()
            paragraph = self._append_code_line(document, line, layout)
            if row == 0 and layout.options.contents and not layout.options.file_titles:
                layout.anchor(paragraph, index)

    def _append_code_line(self, document, line: str, layout: WordFormat):
        """追加单行代码段，空行保留为空段。"""
        paragraph = document.add_paragraph()
        layout.style_code(paragraph, paragraph.add_run(line))
        return paragraph
