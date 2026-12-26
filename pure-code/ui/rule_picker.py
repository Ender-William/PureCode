"""按名称和扩展名筛选语言，选择操作仍由编辑器处理未保存确认。"""

from html import escape
from typing import Callable

from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtGui import QKeyEvent, QKeySequence, QShortcut
from PySide6.QtWidgets import QStackedWidget, QVBoxLayout, QWidget

from InstructionX_UIKit.components import ListWidget

from ..function.models import FIELD_BUILTIN, FIELD_EXTENSIONS, FIELD_NAME
from ..function.rule_snapshot import RuleSnapshot
from .controls import Caption, Search


class _RuleSearch(Search):
    """将搜索框的回车和首次 Esc 限定在搜索区，防止表单被意外提交或关闭。"""

    def keyPressEvent(self, event: QKeyEvent) -> None:
        """回车选第一条，Esc 优先清除搜索，其他按键交给 UIKit。"""
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            event.accept()
            self.returnPressed.emit()
        elif event.key() == Qt.Key.Key_Escape and self.text():
            event.accept()
            self.clear()
        else:
            super().keyPressEvent(event)


class RulePicker(QWidget):
    """只过滤可见行，保留当前表单和语言项的关联。"""

    def __init__(self, tr: Callable, parent: QWidget) -> None:
        super().__init__(parent)
        self._tr = tr
        self._rows = []
        self.search = _RuleSearch(self)
        self.search.setPlaceholderText(tr("language", "search"))
        self.search.setAccessibleName(self.search.placeholderText())
        self.list = ListWidget(parent=self)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.empty = Caption(self, centered=True)
        self.empty.setText(tr("language", "no_match"))
        self.empty.setWordWrap(True)
        self._build()
        self.search.textChanged.connect(self._filter)
        self.search.returnPressed.connect(self._choose)
        self._find = QShortcut(QKeySequence.StandardKey.Find, self)
        self._find.activated.connect(self._focus)

    def _build(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self._pages = QStackedWidget(self)
        self._pages.addWidget(self.list)
        self._pages.addWidget(self.empty)
        layout.addWidget(self.search)
        layout.addWidget(self._pages, 1)

    def _focus(self) -> None:
        self.search.setFocus()
        self.search.selectAll()

    def populate(self, snapshot: RuleSnapshot, selected: str | None) -> None:
        """只在读取新快照后重建列表。重命名或另存后直接定位到新名称。"""
        with QSignalBlocker(self.list), QSignalBlocker(self.search):
            self.search.clear()
            self.list.clear()
            self._rows.clear()
            for rule in snapshot.by_name.values():
                name = rule[FIELD_NAME]
                label = self._label(rule, name in snapshot.overridden)
                item = self.list.add_item(label, data=name)
                extensions = rule[FIELD_EXTENSIONS]
                item.setToolTip(escape(f"{label} · {', '.join(extensions)}"))
                terms = (name, *extensions)
                self._rows.append((item, tuple(term.casefold() for term in terms)))
                if name == selected:
                    self.list.setCurrentItem(item)
        self._filter()

    def _label(self, rule: dict, modified: bool) -> str:
        if not rule.get(FIELD_BUILTIN):
            return rule[FIELD_NAME]
        tag = self._tr("language", "tag_overridden" if modified else "tag_builtin")
        return f"{rule[FIELD_NAME]} {tag}"

    def _filter(self) -> None:
        """不通过过滤自动选中其他行，避免搜索时弹出放弃编辑提示。"""
        text = self.search.text().strip().casefold()
        with QSignalBlocker(self.list):
            for item, terms in self._rows:
                item.setHidden(not any(text in term for term in terms))
        empty = all(item.isHidden() for item, _ in self._rows)
        self._pages.setCurrentWidget(self.empty if empty else self.list)

    def _choose(self) -> None:
        first = next((item for item, _ in self._rows if not item.isHidden()), None)
        if first is not None:
            self.list.setCurrentItem(first)
