"""支持三态选择、搜索和批量操作的 UIKit 项目文件树。"""

from html import escape
from typing import Callable

from PySide6.QtCore import QSignalBlocker, QSize, Qt, QTimer, Signal
from PySide6.QtWidgets import QHBoxLayout, QTreeWidgetItem, QWidget

from InstructionX_UIKit import T, ThemeManager
from InstructionX_UIKit.components import Card, Tree
from InstructionX_UIKit.icons import get_icon

from ..function.manifest import Manifest
from ..function.source_reader import EmptyKind
from .controls import Elided, IconTool, Search, Tool

PATH_SEPARATOR = "/"
PATH_ROLE = Qt.ItemDataRole.UserRole
CHECK = Qt.CheckState.Checked
UNCHECK = Qt.CheckState.Unchecked
ICON_SIZE = 15
SEARCH_DELAY_MS = 120


class FileTreePanel(Card):
    """按路径缓存叶节点和勾选集合，一次联动只通知一次外部视图。"""

    checked_changed = Signal()

    def __init__(self, tr: Callable[..., str], parent=None) -> None:
        super().__init__(parent=parent)
        self._tr = tr
        self._paths: dict[str, QTreeWidgetItem] = {}
        self._directories: dict[tuple, QTreeWidgetItem] = {}
        self._checked: set[str] = set()
        self._deselected: set[str] = set()
        self._empty_files: dict[str, EmptyKind] = {}
        self._tree = Tree(checkable=True, parent=self)
        self._tree.setUniformRowHeights(True)
        self._tree.setIconSize(QSize(ICON_SIZE, ICON_SIZE))
        self._stats = Elided(self, 12)
        self._search = Search(self)
        self.filter = IconTool("filter", self)
        self.order = Tool("sort", self, "text")
        self._pending = QTimer(self, singleShot=True, interval=0)
        self._query = QTimer(self, singleShot=True, interval=SEARCH_DELAY_MS)
        self._build_ui()
        self._connect()
        self.retranslate()

    def _build_ui(self) -> None:
        """标题右侧放置全选、清除与类型筛选。"""
        extra = QWidget(self)
        self.select_all = IconTool("check-square", extra)
        self.clear_all = IconTool("erase", extra)
        tools = QHBoxLayout(extra)
        tools.setContentsMargins(0, 0, 0, 0)
        tools.setSpacing(0)
        for item in (self.select_all, self.clear_all, self.filter):
            tools.addWidget(item)
        self.set_extra(extra)
        self.body_layout().addWidget(self._search)
        self.body_layout().addWidget(self._tree, 1)
        row = QHBoxLayout()
        row.addWidget(self._stats, 1)
        row.addWidget(self.order)
        self.body_layout().addLayout(row)

    def _connect(self) -> None:
        self._tree.itemChanged.connect(self._on_item_changed)
        self._pending.timeout.connect(self._notify)
        self._search.textChanged.connect(lambda: self._query.start())
        self._search.returnPressed.connect(self._filter)
        self._query.timeout.connect(self._filter)
        self.select_all.clicked.connect(lambda: self._mark_visible(CHECK))
        self.clear_all.clicked.connect(lambda: self._mark_visible(UNCHECK))
        ThemeManager.instance().theme_changed.connect(self._icons)

    def load_files(self, files: list[str], checked: set[str] | None = None, *, refilter: bool = False,
                   zero_bytes: set[str] | None = None) -> None:
        """加载路径，checked 缺省时全选。新扫描传入零字节集合，None 沿用上次检查。"""
        self._pending.stop()
        self._query.stop()
        if not refilter:
            self._deselected.clear()
        if zero_bytes is not None:
            self._empty_files = dict.fromkeys(zero_bytes, EmptyKind.ZERO_BYTES)
        with QSignalBlocker(self._tree), QSignalBlocker(self._search):
            self._search.clear()
            self._tree.clear()
            self._paths.clear()
            self._directories.clear()
            self._checked = set(files) if checked is None else set(files).intersection(checked)
            for path in files:
                self._add_path(path)
            self._icons()
            self._tree.expand_all()
        self._notify()

    def _add_path(self, relative: str) -> None:
        """只把实际文件纳入选择缓存，目录状态由 Qt 三态联动维护。"""
        parts = relative.split(PATH_SEPARATOR)
        parent = None
        for depth, name in enumerate(parts[:-1], 1):
            key = tuple(parts[:depth])
            if key not in self._directories:
                self._directories[key] = self._tree.add_item(name, parent=parent)
            parent = self._directories[key]
        item = self._tree.add_item(parts[-1], parent=parent)
        item.setData(0, PATH_ROLE, relative)
        if relative in self._checked:
            item.setCheckState(0, CHECK)
        self._paths[relative] = item
        if relative in self._empty_files:
            self._mark_empty(relative)

    def apply_review(self, report: Manifest) -> None:
        """用本次检查更新空文件标记，保留未勾选路径的上次结果且不改变选择。"""
        with QSignalBlocker(self._tree):
            for entry in report.entries:
                path = entry.path
                kind = entry.empty_kind if entry.is_empty_file else None
                if self._empty_files.get(path) == kind:
                    continue
                if kind:
                    self._empty_files[path] = kind
                else:
                    self._empty_files.pop(path)
                self._mark_empty(path)

    def _mark_empty(self, path: str) -> None:
        """提示仅附在显示名后面，搜索、排序和定位仍使用原始相对路径。"""
        item = self._paths.get(path)
        if item is None:
            return
        kind = self._empty_files.get(path)
        suffix = "  ·  " + self._tr("issue", kind.value) if kind else ""
        item.setText(0, path.rsplit(PATH_SEPARATOR, 1)[-1] + suffix)
        item.setToolTip(0, escape(path + suffix) if suffix else "")

    def _icons(self) -> None:
        """同一主题下复用目录图标，避免逐节点解析 SVG。"""
        folder = get_icon("folder", ICON_SIZE, color=T("color.primary"))
        with QSignalBlocker(self._tree):
            for item in self._directories.values():
                item.setIcon(0, folder)

    def refiltered(self, files: list[str]) -> set[str]:
        """同一会话中暂时隐藏的文件重现时保留其未选状态，新纳入的类型默认勾选。"""
        self._deselected.update(self._paths.keys() - self._checked)
        self._deselected.difference_update(self._checked)
        return set(files) - self._deselected

    def checked_count(self) -> int:
        """返回当前勾选数，无需遍历 Qt 节点。"""
        return len(self._checked)

    def checked_files(self) -> list[str]:
        """始终返回事件发生时的最新选择，过滤不改变遍历顺序。"""
        return [path for path in self._paths if path in self._checked]

    def retranslate(self) -> None:
        """重取标题、搜索提示、统计和按钮说明。"""
        self.set_title(self._tr("workspace", "files"))
        self._search.setPlaceholderText(self._tr("tree", "search"))
        pairs = ((self.filter, self._tr("workspace", "types")),
                 (self.select_all, self._tr("tree", "select_visible")),
                 (self.clear_all, self._tr("tree", "clear_visible")))
        for tool, hint in pairs:
            tool.describe(hint)
        with QSignalBlocker(self._tree):
            for path in self._empty_files:
                self._mark_empty(path)
        self._update_stats()

    def locate(self, relative: str) -> None:
        """清除阻挡定位的搜索条件，聚焦目标但不改变选择。"""
        item = self._paths.get(relative)
        if item is not None:
            self._search.clear()
            self._filter()
            self._tree.setCurrentItem(item)
            self._tree.scrollToItem(item)
            self._tree.setFocus()

    def _filter(self) -> None:
        """按完整路径筛选。只显示部分后代时禁用父级勾选，避免误改隐藏项。"""
        self._query.stop()
        text = self._search.text().strip().casefold()
        visible = set()
        for path, item in self._paths.items():
            match = text in path.casefold()
            item.setHidden(not match)
            if match and text:
                parts = path.split(PATH_SEPARATOR)
                visible.update(tuple(parts[:end]) for end in range(1, len(parts)))
        with QSignalBlocker(self._tree):
            for key, item in self._directories.items():
                item.setHidden(bool(text) and key not in visible)
                flag = Qt.ItemFlag.ItemIsUserCheckable
                item.setFlags(item.flags() & ~flag if text else item.flags() | flag)
                if text and key in visible:
                    item.setExpanded(True)
        self._update_stats()

    def _mark_visible(self, state: Qt.CheckState) -> None:
        """仅批量操作当前搜索范围，立即刷新一次。"""
        if self._query.isActive():
            self._filter()
        for item in self._paths.values():
            if not item.isHidden():
                item.setCheckState(0, state)
        self.flush()

    def _on_item_changed(self, item: QTreeWidgetItem, _column: int) -> None:
        """逐叶同步缓存，父节点的多次通知不触发重复统计。"""
        path = item.data(0, PATH_ROLE)
        if path:
            self._record(path, item.checkState(0) == CHECK)

    def _record(self, path: str, checked: bool) -> None:
        if checked == (path in self._checked):
            return
        if checked:
            self._checked.add(path)
        else:
            self._checked.discard(path)
        if not self._pending.isActive():
            self._pending.start()

    def flush(self) -> None:
        """导出或排序前同步待处理的状态变更，避免使用上一次确认。"""
        if self._pending.isActive():
            self._pending.stop()
            self._notify()

    def _notify(self) -> None:
        self._update_stats()
        self.checked_changed.emit()

    def _update_stats(self) -> None:
        self._stats.display(self._tr("tree", "stats", checked=len(self._checked), total=len(self._paths))
                            if self._paths else self._tr("tree", "empty_hint"))
