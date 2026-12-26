"""在导出前核对输入与目标路径，避免源文件成为文档保存目标。"""

import os
import stat
from dataclasses import dataclass
from pathlib import Path

from .operation import checkpoint

DOCX_SUFFIX = ".docx"
PDF_SUFFIX = ".pdf"
INVALID_PACKAGE = "生成的 Word 文档未通过完整性检查，已停止保存。"


class OutputConflictError(ValueError):
    """导出目标不安全。框架异步回调只保留异常文本，UI 按下列常量翻译。"""

    SOURCE = "输出与输入为同一文件，请另选保存位置或从输入中移除该文件。"
    TARGET = "目标已存在且不是普通 .docx 文件，请选择新的 .docx 路径。"
    PDF_TARGET = "请选择普通的 .pdf 文件，不能写入其他格式、目录或链接。"
    CHANGED = "目标文件在导出期间发生变化，请核对后重试或另存为新文件。"
    EMPTY = "没有可导出的正文，已保留原文档，请检查勾选、筛选条件和读取日志。"


@dataclass(frozen=True, slots=True)
class OutputTarget:
    """记录本次导出的绝对目标路径和原始文件身份，用于检查输入冲突。"""

    path: Path
    original: os.stat_result | None

    @classmethod
    def inspect(cls, output_path: str | Path) -> "OutputTarget":
        """读取目标元数据，不跟随末端符号链接。查询失败时抛出 OSError。"""
        path = Path(os.path.abspath(output_path))
        try:
            return cls(path, path.lstat())
        except FileNotFoundError:
            return cls(path, None)

    def check_inputs(self, root: Path, ordered_files: list[str], suffix: str = DOCX_SUFFIX) -> None:
        """核对项目根目录与有序输入清单，冲突抛出 OutputConflictError，查询失败抛出 OSError。"""
        project = root.absolute()
        for relative in ordered_files:
            checkpoint()
            source = Path(os.path.abspath(project / relative))
            if source == self.path or self._same_file(source):
                raise OutputConflictError(OutputConflictError.SOURCE)
        self.check_type(suffix)

    def check_type(self, suffix: str = DOCX_SUFFIX) -> None:
        """仅允许替换同类型的普通文件。新增 PDF 也必须明确指定扩展名。"""
        if suffix == PDF_SUFFIX:
            if self.path.suffix.lower() != PDF_SUFFIX or self.original and not stat.S_ISREG(self.original.st_mode):
                raise OutputConflictError(OutputConflictError.PDF_TARGET)
            return
        if self.original is None:
            return
        if not stat.S_ISREG(self.original.st_mode) or self.path.suffix.lower() != DOCX_SUFFIX:
            raise OutputConflictError(OutputConflictError.TARGET)

    def check_unchanged(self) -> None:
        """若目标被创建、移除、替换或修改则抛出 OutputConflictError，查询失败抛出 OSError。"""
        current = self.inspect(self.path).original
        if self.original is None and current is None:
            return
        if self.original is None or current is None:
            raise OutputConflictError(OutputConflictError.CHANGED)
        if not os.path.samestat(self.original, current):
            raise OutputConflictError(OutputConflictError.CHANGED)
        if self.original.st_size != current.st_size or self.original.st_mtime_ns != current.st_mtime_ns:
            raise OutputConflictError(OutputConflictError.CHANGED)

    def _same_file(self, source: Path) -> bool:
        """比较文件身份以识别硬链接和指向目标的输入链接，缺失输入沿用跳过语义。"""
        if self.original is None:
            return False
        try:
            return os.path.samestat(source.stat(), self.original)
        except FileNotFoundError:
            return False
