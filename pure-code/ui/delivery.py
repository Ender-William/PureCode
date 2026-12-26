"""Word 模板编辑与最近一次成功导出结果的打开操作。"""

from html import escape
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QObject, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QDialog, QFileDialog, QHBoxLayout, QWidget

from InstructionX_UIKit import T
from InstructionX_UIKit.components import Message

from ..function.document_options import DocumentOptions
from ..function.page_selection import PagePreview, PageRange
from .controls import Elided, Glyph, SMALL_ICON, Tool
from .document_dialog import DocumentDialog
from .page_dialog import PageDialog
from .project_memory import ProjectMemory
from .review_session import ReviewSession

MODULE = "pure-code.delivery"
DOCUMENT_TYPES = {".docx", ".pdf"}


class ResultBar(QWidget):
    """保留最近一次成功的路径，用户点击后才通过系统关联程序打开。"""

    def __init__(self, tr: Callable, logger, parent: QWidget) -> None:
        super().__init__(parent)
        self._tr = tr
        self._logger = logger
        self._path = None
        self.name = Elided(self, 12, "text.primary", 600)
        self.document = Tool("open-new-window", self, "default", "sm")
        self.directory = Tool("folder", self, "text", "sm")
        self.document.clicked.connect(lambda: self._open(False))
        self.directory.clicked.connect(lambda: self._open(True))
        row = QHBoxLayout(self)
        row.setSpacing(T("layout.inline.gap"))
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(Glyph("check-circle", SMALL_ICON, self, "color.success"))
        row.addWidget(self.name, 1)
        row.addWidget(self.document)
        row.addWidget(self.directory)
        self.hide()

    def retranslate(self) -> None:
        """跟随插件本地化设置。"""
        self.document.setText(self._tr("word", "open"))
        self.directory.setText(self._tr("word", "folder"))

    def saved(self, path: str) -> None:
        """路径过长时省略中段，悬停显示全名。仅为支持的文档类型启用打开。"""
        self._path = Path(path).absolute()
        self.name.display(self._path.name)
        self.name.setToolTip(escape(str(self._path)))
        self.name.setAccessibleName(str(self._path))
        self.document.setEnabled(self._path.suffix.lower() in DOCUMENT_TYPES)
        self.show()

    def _open(self, folder: bool) -> None:
        if self._path is None:
            return
        path = self._path.parent if folder else self._path
        valid = path.is_dir() if folder else path.is_file() and self.document.isEnabled()
        if valid and QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))):
            return
        if self._logger:
            self._logger.error(MODULE, f"无法打开导出结果：{path}")
        Message.error(self, self._tr("word", "open_failed"))


class Delivery(QObject):
    """版式独立于正文检查，编辑或恢复模板后复用清单的行宽数据。"""

    def __init__(self, tr: Callable, logger, memory: ProjectMemory, review: ReviewSession,
                 parent: QWidget) -> None:
        super().__init__(parent)
        self._tr = tr
        self._logger = logger
        self._memory = memory
        self._review = review
        self.result = ResultBar(tr, logger, parent)
        self.project = ""

    def start(self, path: str) -> None:
        """打开另一项目时收起此前结果。"""
        self.project = Path(path).name
        self.result.hide()

    def current(self) -> DocumentOptions:
        """验证已保存版式，损坏时告知并退回标准模板。"""
        try:
            return DocumentOptions.parse(self._memory.document)
        except ValueError as exc:
            if self._logger:
                self._logger.warning(MODULE, f"恢复文档版式失败：{exc}")
            self._memory.document = {}
            Message.warning(self.parent(), self._tr("word", "bad_saved"))
            return DocumentOptions()

    def choose_pages(self, proof: PagePreview) -> tuple[str, PageRange] | None:
        """关闭或取消保存时保留既有 DOCX 输出位置。"""
        dialog = PageDialog(self._tr, proof, self.parent())
        try:
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return None
            base = self._memory.output or f"{self.project}_code.docx"
            path, _ = QFileDialog.getSaveFileName(
                self.parent(), self._tr("page", "path_title"), str(Path(base).with_suffix(".pdf")),
                self._tr("page", "path_filter"))
            return (path, dialog.selection()) if path else None
        finally:
            dialog.deleteLater()

    def configure(self) -> None:
        """用户确认编辑后更新当前项目，取消时保留之前的全部设置。"""
        report = self._review.report
        metrics = report.metrics if report else None
        dialog = DocumentDialog(self._tr, self.project, self.current(), metrics, self.parent())
        try:
            if dialog.exec() == QDialog.DialogCode.Accepted:
                self._memory.document = dialog.options().dump()
                self._memory.schedule()
                Message.success(self.parent(), self._tr("word", "applied"))
        finally:
            dialog.deleteLater()
