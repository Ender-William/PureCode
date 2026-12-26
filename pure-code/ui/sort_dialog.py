"""UIKit 多选排序，支持搜索、按组移动、恢复默认以及内部拖拽。"""

from functools import partial
from html import escape
from typing import Callable

from PySide6.QtCore import QItemSelectionModel, QSignalBlocker, Qt, QTimer
from PySide6.QtWidgets import QAbstractItemView, QHBoxLayout, QVBoxLayout, QWidget

from InstructionX_UIKit.components import Button, Dialog, ListWidget

from ..function.file_order import Movement, move_paths
from .controls import Caption, Search, Tool

LIST_MIN_HEIGHT = 285
LIST_ITEM_HEIGHT = 29
DIALOG_MIN_WIDTH = 610
DELAY_MS = 120
MOVES = ((Movement.TOP, "align-top-box"), (Movement.UP, "arrow-up"),
         (Movement.DOWN, "arrow-down"), (Movement.BOTTOM, "align-bottom-box"))


class SortDialog(Dialog):
    """文件排序编辑器，只有确认对话框才将新顺序交给项目。"""

    def __init__(self, tr: Callable, ordered_files: list[str], default_files: list[str], parent=None) -> None:
        super().__init__(parent, title=tr("sort", "title"),
                         ok_text=tr("dialog", "ok"), cancel_text=tr("dialog", "cancel"))
        self._tr = tr
        self._default_files = list(default_files)
        self._list = ListWidget(item_height=LIST_ITEM_HEIGHT, parent=self)
        self._search = Search(self)
        self._search.setPlaceholderText(tr("sort", "search"))
        self._stats = Caption(self, 12)
        self._delay = QTimer(self, interval=DELAY_MS, singleShot=True)
        self._delay.timeout.connect(self._filter)
        self._search.textChanged.connect(lambda: self._delay.start())
        self._search.returnPressed.connect(self._filter)
        self._list.itemSelectionChanged.connect(self._summary)
        self.setMinimumWidth(DIALOG_MIN_WIDTH)
        self.set_content(self._build_content())
        self._fill(ordered_files)

    def ordered_files(self) -> list[str]:
        """返回完整顺序，保留当前搜索未命中的文件。"""
        return [self._list.item(row).text() for row in range(self._list.count())]

    def _build_content(self) -> QWidget:
        content = QWidget(self)
        layout = QVBoxLayout(content)
        hint = Caption(content)
        hint.setText(self._tr("sort", "hint"))
        hint.setWordWrap(True)
        layout.addWidget(hint)
        layout.addWidget(self._search)
        layout.addLayout(self._build_buttons(content))
        self._setup_list()
        layout.addWidget(self._list, 1)
        layout.addWidget(self._stats)
        return content

    def _setup_list(self) -> None:
        """长路径省略中段，悬停提供完整路径，避免逐项额外初始化。"""
        self._list.setMinimumHeight(LIST_MIN_HEIGHT)
        self._list.setUniformItemSizes(True)
        self._list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._list.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self._list.setMouseTracking(True)
        self._list.itemEntered.connect(lambda item: item.setToolTip(escape(item.text())))
        self._list.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self._list.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self._list.setDefaultDropAction(Qt.DropAction.MoveAction)

    def _build_buttons(self, parent: QWidget) -> QHBoxLayout:
        row = QHBoxLayout()
        for move, icon in MOVES:
            button = Tool(icon, parent)
            button.setText(self._tr("sort", move.value))
            button.clicked.connect(partial(self._move, move))
            row.addWidget(button)
        row.addStretch(1)
        reset = Button(self._tr("sort", "reset_default"), variant="text", parent=parent)
        reset.clicked.connect(lambda: self._fill(self._default_files))
        row.addWidget(reset)
        return row

    def _fill(self, files: list[str], selected: set[str] | None = None) -> None:
        """批量填充并在移动后保留多选，清除搜索以便核对真实顺序。"""
        self._delay.stop()
        with QSignalBlocker(self._search), QSignalBlocker(self._list):
            self._search.clear()
            self._list.clear()
            self._list.addItems(files)
            self._list.setDragEnabled(True)
            if selected:
                self._restore(files, selected)
        self._summary()

    def _restore(self, files: list[str], selected: set[str]) -> None:
        first = None
        for row, name in enumerate(files):
            if name in selected:
                self._list.item(row).setSelected(True)
                if first is None:
                    first = row
        if first is not None:
            self._list.setCurrentRow(first, QItemSelectionModel.SelectionFlag.NoUpdate)
            self._list.scrollToItem(self._list.item(first))

    def _move(self, movement: Movement) -> None:
        """传递用户可见的选区给排序策略。"""
        if self._delay.isActive():
            self._filter()
        selection = {item.text() for item in self._list.selectedItems() if not item.isHidden()}
        if selection:
            self._fill(move_paths(self.ordered_files(), selection, movement), selection)

    def _filter(self) -> None:
        """隐藏未匹配的文件，搜索中禁用拖拽以避免落点歧义。"""
        self._delay.stop()
        query = self._search.text().strip().casefold()
        with QSignalBlocker(self._list):
            for row in range(self._list.count()):
                item = self._list.item(row)
                hidden = query not in item.text().casefold()
                item.setHidden(hidden)
                if hidden:
                    item.setSelected(False)
        self._list.setDragEnabled(not query)
        self._summary()

    def _summary(self) -> None:
        self._stats.setText(self._tr("sort", "selection", count=len(self._list.selectedItems()),
                                     total=self._list.count()))
