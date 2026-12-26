"""UIKit 差异预览。当前行复用清单中的源文本和词法规则，不重新读取磁盘。"""

from typing import Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from InstructionX_UIKit.code_editor import CodeEditor, DiffEditor, language_for_file
from InstructionX_UIKit.components import Button, Dialog, Pagination, SegmentedControl, Switch

from ..function.comparison import PAGE_CHARS, Comparison, can_compare
from ..function.manifest import Choice, line_count
from .controls import Caption, Elided

PREFERRED_WIDTH = 1100
PREFERRED_HEIGHT = 700
SCREEN_MARGIN = 28


def size_dialog(dialog: Dialog, width: int = PREFERRED_WIDTH, height: int = PREFERRED_HEIGHT) -> None:
    """按当前屏幕的可用区域约束编辑窗口，给任务栏和阴影预留空间。"""
    area = dialog.screen().availableGeometry()
    dialog.resize(min(width, area.width() - SCREEN_MARGIN), min(height, area.height() - SCREEN_MARGIN))


def _translated_diff(tr: Callable, parent: QWidget) -> DiffEditor:
    """UIKit 尚未提供工具栏翻译接口，仅更新直系控件的公开文案属性。"""
    diff = DiffEditor(parent)
    diff.set_revert_enabled(False)
    direct = Qt.FindChildOption.FindDirectChildrenOnly
    controls = diff.findChildren(Button, options=direct)
    for control, key in zip(controls, ("prev", "next")):
        control.setText(tr("compare", key))
    modes = diff.findChild(SegmentedControl, options=direct)
    if modes is not None:
        modes.set_items([tr("compare", key) for key in ("side", "inline", "auto")], emit=False)
    return diff


class TextPages(QWidget):
    """大文件只加载当前页，不在 UI 线程构造全量差异或高亮超长单行。"""

    def __init__(self, title: str, text: str, parent=None) -> None:
        super().__init__(parent)
        self._text = text
        self.editor = CodeEditor(self)
        self.editor.set_readonly(True)
        self.editor.set_minimap_visible(False)
        self.editor.set_language("plain")
        self.pager = Pagination(total=len(text), page_size=PAGE_CHARS, parent=self)
        self.pager.set_size("sm")
        self.pager.setVisible(len(text) > PAGE_CHARS)
        self.pager.currentChanged.connect(self._show)
        layout = QVBoxLayout(self)
        label = Caption(self, 13, "text.primary", 600)
        label.setText(title)
        layout.addWidget(label)
        layout.addWidget(self.editor, 1)
        layout.addWidget(self.pager, 0, Qt.AlignmentFlag.AlignCenter)
        self._show(1)

    def _show(self, index: int) -> None:
        start = (index - 1) * PAGE_CHARS
        self.editor.set_text(self._text[start:start + PAGE_CHARS])


class CompareDialog(Dialog):
    """原文和候选结果只读对照。仅在明确应用时把选择交还给主界面。"""

    def __init__(self, tr: Callable, comparison: Comparison, parent=None) -> None:
        super().__init__(parent, title=tr("compare", "title"), ok_text=tr("compare", "apply"),
                         cancel_text=tr("compare", "close"))
        self._tr = tr
        self._model = comparison
        self._entry = comparison.entry
        self._keep = Switch(checked=comparison.keep_source, size="sm", parent=self)
        self._blank = Switch(checked=comparison.remove_blank_lines, size="sm", parent=self)
        self._count = Caption(self, 12)
        self._note = Caption(self, 12)
        self._note.setWordWrap(True)
        self._large = not can_compare(self._entry.source.text) or not can_compare(self._entry.code)
        self.set_content(self._build())
        self._refresh()
        size_dialog(self)

    def options(self) -> tuple[Choice, bool]:
        """返回当前文件决定与全局空行开关。"""
        return self._model.choice(self._keep.isChecked()), self._blank.isChecked()

    def _build(self) -> QWidget:
        content = QWidget(self)
        layout = QVBoxLayout(content)
        name = Elided(content, 14, "text.primary", 600)
        name.display(self._entry.path)
        layout.addWidget(name)
        if self._large:
            layout.addLayout(self._pages(), 1)
            self.ok_button().hide()
        else:
            self.diff = _translated_diff(self._tr, self)
            layout.addLayout(self._settings())
            layout.addWidget(self.diff, 1)
        layout.addWidget(self._note)
        return content

    def _pages(self) -> QHBoxLayout:
        row = QHBoxLayout()
        before = self._entry.source.text
        self.original = TextPages(self._tr("compare", "original"), before, self)
        self.cleaned = TextPages(self._tr("compare", "cleaned"), self._entry.code, self)
        row.addWidget(self.original, 1)
        row.addWidget(self.cleaned, 1)
        return row

    def _settings(self) -> QHBoxLayout:
        row = QHBoxLayout()
        for key, switch in (("keep", self._keep), ("blanks", self._blank)):
            label = Caption(self)
            label.setText(self._tr("compare", key))
            switch.setAccessibleName(label.text())
            switch.toggled.connect(self._refresh)
            row.addWidget(switch)
            row.addWidget(label)
        row.addStretch(1)
        row.addWidget(self._count)
        return row

    def _refresh(self) -> None:
        """小文件切换后即时展示，长文件使用完整分页正文。"""
        if self._large:
            self._note.setText(self._tr("compare", "large"))
            return
        self._blank.setEnabled(not self._keep.isChecked())
        before = self._entry.source.text
        result = self._model.preview(self._keep.isChecked(), self._blank.isChecked())
        self.diff.set_documents(before, result.code, language_for_file(self._entry.path),
                                self._tr("compare", "original"), self._tr("compare", "cleaned"))
        self._count.setText(self._tr("compare", "info", before=line_count(before), after=line_count(result.code)))
        self._note.setText(self._tr("compare", "uncertain" if result.uncertain else "risk"))
        self._note.setVisible(result.uncertain or not self._entry.included)
        self.ok_button().setEnabled(self.options() != (self._entry.choice, self._model.remove_blank_lines))
