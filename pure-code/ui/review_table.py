"""检查清单的分批显示、过滤与单行定位，不在主线程处理文件。"""

from html import escape
from typing import Callable

from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QAbstractItemView, QHBoxLayout, QHeaderView, QVBoxLayout, QWidget

from InstructionX_UIKit import T, ThemeManager
from InstructionX_UIKit.components import Pagination, SegmentedControl, Table

from ..function.manifest import Entry, line_count
from ..function.source_reader import Issue
from .controls import Search

PAGE_SIZE = 100
ROW_HEIGHT = 32
MIN_COLUMN_WIDTH = 64
OTHER_WIDTHS = (98, 87, 88)
STATE_MIN_WIDTH = 155
STATE_MAX_WIDTH = 210
NARROW_WIDTH = 560
COMPACT_WIDTH = 460
COLUMNS = ("path", "language", "encoding", "count", "state")
INDEX_PATH = COLUMNS.index("path")
INDEX_STATE = COLUMNS.index("state")
INDEX_LANGUAGE = COLUMNS.index("language")
INDEX_ENCODING = COLUMNS.index("encoding")
FILTER_ISSUES = 1
FILTER_EMPTY = 2
PLACEHOLDER = "—"


def review_reasons(entry: Entry, tr: Callable) -> list[str]:
    """将原文为空的具体原因放在首位，仍展示配置、未知类型等其他提示。"""
    if entry.is_empty_file:
        other = [tr("issue", reason.value) for reason in entry.issues if reason != Issue.EMPTY]
        return [tr("issue", entry.empty_kind.value), *other]
    return [tr("issue", reason.value) for reason in entry.issues]


class ReviewTable(QWidget):
    """有序清单只创建当前页单元格，搜索匹配完整相对路径。"""

    selected = Signal(object)
    activated = Signal(object)

    def __init__(self, tr: Callable, parent=None) -> None:
        super().__init__(parent)
        self._tr = tr
        self._all = ()
        self._empty_count = 0
        self._state_width = STATE_MIN_WIDTH
        self._filtered = []
        self._shown = []
        self._path = ""
        self.search = Search(self)
        self.mode = SegmentedControl(parent=self)
        self.table = Table(sortable=False, parent=self)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.set_row_height(ROW_HEIGHT)
        self.table.setWordWrap(False)
        self.table.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self.pager = Pagination(page_size=PAGE_SIZE, parent=self)
        self.pager.set_size("sm")
        self._build()
        self._connect()

    def _build(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(T("layout.card.gap"))
        row = QHBoxLayout()
        row.addWidget(self.search, 1)
        row.addWidget(self.mode)
        layout.addLayout(row)
        layout.addWidget(self.table, 1)
        layout.addWidget(self.pager, 0, Qt.AlignmentFlag.AlignCenter)

    def _connect(self) -> None:
        self.search.textChanged.connect(self._refilter)
        self.mode.currentChanged.connect(self._refilter)
        self.pager.currentChanged.connect(self._render)
        self.table.currentCellChanged.connect(self._select)
        self.table.cellActivated.connect(self._activate)
        ThemeManager.instance().theme_changed.connect(self._paint_states)

    def retranslate(self) -> None:
        """切换语言时保持过滤和光标位置。"""
        self.search.setPlaceholderText(self._tr("review", "filter"))
        self._update_modes()
        self._render()

    def _update_modes(self) -> None:
        """计数始终针对完整清单，搜索只缩小可见行。更新标签后恢复筛选。"""
        mode = max(0, self.mode.current())
        label = self._tr("review", "empty_files", count=self._empty_count)
        self.mode.set_items([self._tr("review", "all"), self._tr("review", "issues"), label], emit=False)
        self.mode.set_current(mode, animate=False, emit=False)
        self.mode.setToolTip(self._tr("review", "empty_hint"))
        self.mode.setAccessibleName(self._tr("review", "scope"))

    def populate(self, entries: tuple[Entry, ...], reset: bool = False, *, empty_count: int | None = None) -> None:
        """呈现新清单，可直接复用空文件计数。reset 为真时同时清空筛选和焦点。"""
        self._all = entries
        self._empty_count = sum(row.is_empty_file for row in entries) if empty_count is None else empty_count
        self._update_modes()
        if reset:
            self._path = ""
            with QSignalBlocker(self.search):
                self.search.clear()
            self.mode.set_current(0, animate=False, emit=False)
        self._refilter()

    def _refilter(self) -> None:
        query = self.search.text().strip().casefold()
        mode = self.mode.current()
        self._filtered = [row for row in self._all if (mode != FILTER_ISSUES or row.issues)
                          and (mode != FILTER_EMPTY or row.is_empty_file)
                          and query in row.path.casefold()]
        index = next((i for i, row in enumerate(self._filtered) if row.path == self._path), 0)
        with QSignalBlocker(self.pager):
            self.pager.set_total(len(self._filtered))
            self.pager.set_current(index // PAGE_SIZE + 1)
        self.pager.setVisible(len(self._filtered) > PAGE_SIZE)
        self._render()

    def _render(self) -> None:
        """翻页、过滤或语言变化后仅批量加载一页。"""
        start = (max(1, self.pager.current()) - 1) * PAGE_SIZE
        self._shown = self._filtered[start:start + PAGE_SIZE]
        labels = [self._tr("review", key) for key in COLUMNS]
        with QSignalBlocker(self.table):
            self.table.set_empty_text(self._empty_text())
            self.table.set_data(labels, [self._cells(row) for row in self._shown])
            self._resize_columns()
            self._paint_states()
        if not self._shown:
            self.selected.emit(None)
            return
        index = next((i for i, row in enumerate(self._shown) if row.path == self._path), 0)
        self.table.setCurrentCell(index, INDEX_PATH)
        self.table.selectRow(index)

    def _empty_text(self) -> str:
        if self.search.text().strip():
            return self._tr("review", "no_match")
        return self._tr("review", "no_empty" if self.mode.current() == FILTER_EMPTY else "no_issues")

    def _resize_columns(self) -> None:
        """主列随可用宽度伸缩，小窗口允许水平滚动。"""
        header = self.table.horizontalHeader()
        header.setMinimumSectionSize(MIN_COLUMN_WIDTH)
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(INDEX_PATH, QHeaderView.ResizeMode.Stretch)
        for column, width in enumerate(OTHER_WIDTHS, start=1):
            self.table.setColumnWidth(column, width)
        self._state_width = max(STATE_MIN_WIDTH, min(STATE_MAX_WIDTH, self.table.sizeHintForColumn(INDEX_STATE)))
        self._fit_columns()

    def resizeEvent(self, event) -> None:
        """空间不足时把编码和语言移到下方选中行详情。"""
        super().resizeEvent(event)
        previous, current = event.oldSize().width(), event.size().width()
        if any((previous < limit) != (current < limit) for limit in (NARROW_WIDTH, COMPACT_WIDTH)):
            self._fit_columns()

    def _fit_columns(self) -> None:
        """宽屏按当前页的语言和状态文字定宽，窄屏保留路径空间。"""
        if self.table.columnCount():
            self.table.setColumnHidden(INDEX_ENCODING, self.width() < NARROW_WIDTH)
            self.table.setColumnHidden(INDEX_LANGUAGE, self.width() < COMPACT_WIDTH)
            width = STATE_MIN_WIDTH if self.width() < NARROW_WIDTH else self._state_width
            self.table.setColumnWidth(INDEX_STATE, width)

    def _cells(self, entry: Entry) -> list[str]:
        counts = f"{line_count(entry.source.text)} → {line_count(entry.code)}"
        label = self._tr("review", "written" if entry.included else "omitted")
        if entry.issues:
            label += " · " + review_reasons(entry, self._tr)[0]
        return [entry.path, entry.language or PLACEHOLDER, entry.source.encoding or PLACEHOLDER,
                PLACEHOLDER if entry.source.issue else counts, label]

    def _paint_states(self) -> None:
        """状态文字和颜色共同表达结果，提示含全部原因。"""
        for index, row in enumerate(self._shown):
            state = self.table.item(index, INDEX_STATE)
            state.setForeground(QColor(T("color.warning.hover" if row.issues else "color.success")))
            reasons = review_reasons(row, self._tr)
            state.setToolTip(" · ".join(reasons))
            self.table.item(index, INDEX_PATH).setToolTip(escape(row.path))

    def _select(self, row: int, *_args) -> None:
        if 0 <= row < len(self._shown):
            self._path = self._shown[row].path
            self.selected.emit(self._shown[row])

    def _activate(self, row: int, _column: int) -> None:
        if 0 <= row < len(self._shown):
            self.activated.emit(self._shown[row])
