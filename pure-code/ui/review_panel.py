"""检查概览和逐文件处理选择，输入变化时由主控件发起后台复查。"""

from typing import Callable

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QStackedWidget, QVBoxLayout, QWidget

from InstructionX_UIKit import T
from InstructionX_UIKit.components import ComboBox

from ..function.manifest import Action, Choice, Entry, Manifest
from ..function.source_reader import MANUAL_ENCODINGS, EmptyKind
from .controls import Caption, Elided, Glyph, IconTool, Tool
from .review_table import ReviewTable, review_reasons

METRICS = (("included", "success"), ("lines", "text.primary"),
           ("flagged", "warning.hover"), ("skipped", "text.secondary"))
ACTIONS = tuple(Action)
ENCODINGS = ("", *MANUAL_ENCODINGS)
EMPTY_ICON_SIZE = 48
CHOICE_WIDTH = 120
COMPARE_TEXT_WIDTH = 400


class Decisions(QWidget):
    """对当前文件应用处理方式和解码覆盖，绝不默认确认风险文件。"""

    changed = Signal(str, object)
    locate = Signal(str)
    preview = Signal(object)

    def __init__(self, tr: Callable, parent=None) -> None:
        super().__init__(parent)
        self._tr = tr
        self._entry = None
        self.path = Elided(self, 12)
        self.action = ComboBox(parent=self)
        self.encoding = ComboBox(parent=self)
        self.focus_file = IconTool("search", self)
        self.compare = Tool("eye", self)
        self._build()
        self.action.activated.connect(self._apply)
        self.encoding.activated.connect(self._apply)
        self.focus_file.clicked.connect(self._locate)
        self.compare.clicked.connect(lambda: self.preview.emit(self._entry))

    def _build(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.path)
        self.row = QHBoxLayout()
        self.row.setSpacing(T("space.1"))
        self.row.addWidget(self.action)
        self.row.addWidget(self.encoding)
        self.row.addStretch(1)
        self.row.addWidget(self.focus_file)
        self.row.addWidget(self.compare)
        layout.addLayout(self.row)
        for combo in (self.action, self.encoding):
            combo.setMinimumWidth(CHOICE_WIDTH)

    def retranslate(self) -> None:
        """重译动作列表后还原当前行的确认状态。"""
        self.action.set_items([self._tr("review", action.value) for action in ACTIONS])
        self.encoding.set_items([self._tr("review", "auto_encode"), *MANUAL_ENCODINGS])
        self.action.setAccessibleName(self._tr("review", "selected"))
        self.encoding.setAccessibleName(self._tr("review", "encoding"))
        self.compare.setAccessibleName(self._tr("compare", "preview"))
        self.focus_file.describe(self._tr("workspace", "locate"))
        self._fit_actions()
        self.select(self._entry)

    def resizeEvent(self, event) -> None:
        """窄屏收起对照按钮文字，为处理方式和编码留足空间。"""
        super().resizeEvent(event)
        self._fit_actions()

    def _fit_actions(self) -> None:
        self.compare.setText(self.compare.accessibleName() if self.width() >= COMPARE_TEXT_WIDTH else "")

    def select(self, entry: Entry | None) -> None:
        """载入选中行的处理方式与完整风险原因。"""
        self._entry = entry
        empty = bool(entry and entry.is_empty_file)
        self.compare.setEnabled(bool(entry and not entry.source.issue and not empty))
        self.compare.setToolTip(self._tr("review", "empty_source") if empty else self.compare.accessibleName())
        self.setVisible(entry is not None)
        if entry is None:
            return
        self._limit_choices(entry)
        reasons = review_reasons(entry, self._tr)
        metadata = [entry.path, entry.language, entry.source.encoding, *reasons]
        self.path.display("   ·   ".join(filter(None, metadata)))
        self.action.setCurrentIndex(ACTIONS.index(entry.choice.action))
        self.encoding.setCurrentIndex(ENCODINGS.index(entry.choice.encoding))

    def _limit_choices(self, entry: Entry) -> None:
        """空源允许改回自动或手动排除。空白文件仍可尝试重新解码。"""
        for action in (Action.INCLUDE, Action.ORIGINAL):
            option = self.action.model().item(ACTIONS.index(action))
            if option is not None:
                option.setEnabled(not entry.is_empty_file)
        fixed = entry.empty_kind in (EmptyKind.ZERO_BYTES, EmptyKind.BOM_ONLY)
        self.encoding.setEnabled(not fixed or bool(entry.choice.encoding))
        self.action.setToolTip(self._tr("review", "empty_source") if entry.is_empty_file else "")

    def _apply(self) -> None:
        if self._entry:
            choice = Choice(ACTIONS[self.action.currentIndex()], ENCODINGS[self.encoding.currentIndex()])
            self.changed.emit(self._entry.path, choice)

    def _locate(self) -> None:
        if self._entry:
            self.locate.emit(self._entry.path)


class ReviewPanel(QWidget):
    """在同一位置显示检查入口、检查结果和当前文件操作。"""

    def __init__(self, tr: Callable, parent=None) -> None:
        super().__init__(parent)
        self._tr = tr
        self._metrics = {}
        self.stack = QStackedWidget(self)
        self.check = Tool("clipboard-check", self, "primary", "lg")
        self.ready = Caption(self, 16, "text.primary", 600, centered=True)
        self.hint = Caption(self, 13, centered=True)
        self.hint.setWordWrap(True)
        self.files = ReviewTable(tr, self)
        self.decisions = Decisions(tr, self)
        self.files.selected.connect(self.decisions.select)
        self._build()

    def _build(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.stack)
        self.stack.addWidget(self._waiting())
        content = QWidget(self)
        panel = QVBoxLayout(content)
        panel.setContentsMargins(0, 0, 0, 0)
        panel.addLayout(self._summary())
        panel.addWidget(self.files, 1)
        panel.addWidget(self.decisions)
        self.stack.addWidget(content)

    def _waiting(self) -> QWidget:
        page = QWidget(self)
        layout = QVBoxLayout(page)
        layout.setSpacing(T("space.3"))
        layout.addStretch(1)
        layout.addWidget(Glyph("page-search", EMPTY_ICON_SIZE))
        layout.addWidget(self.ready)
        layout.addWidget(self.hint)
        layout.addWidget(self.check, 0, Qt.AlignmentFlag.AlignCenter)
        layout.addStretch(1)
        return page

    def _summary(self) -> QHBoxLayout:
        row = QHBoxLayout()
        for key, color in METRICS:
            value = Caption(self, 21, color, 650)
            label = Caption(self, 12)
            self._metrics[key] = (value, label)
            metric = QVBoxLayout()
            metric.setSpacing(0)
            metric.addWidget(value)
            metric.addWidget(label)
            row.addLayout(metric, 1)
        return row

    def display(self, report: Manifest | None) -> None:
        """更新统计和表格，失效时释放上次检查的源代码引用。"""
        self.stack.setCurrentIndex(int(report is not None))
        if report:
            summary = report.summary()
            for key, (value, _) in self._metrics.items():
                value.setText(f"{summary[key]:,}")
        self.files.populate(report.entries if report else (), reset=report is None,
                            empty_count=report.empty_files if report else 0)

    def retranslate(self) -> None:
        """重译统计、操作和检查指引。"""
        self.ready.setText(self._tr("workspace", "ready"))
        self.hint.setText(self._tr("workspace", "ready_hint"))
        self.check.setText(self._tr("workspace", "check"))
        for key, (_, label) in self._metrics.items():
            label.setText(self._tr("review", key))
        self.files.retranslate()
        self.decisions.retranslate()
