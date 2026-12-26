"""按文件类型和项目相对路径筛选，先核对数量，再替换当前工作区。"""

from typing import Callable

from PySide6.QtCore import QSignalBlocker
from PySide6.QtWidgets import (
    QHBoxLayout,
    QFrame,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from InstructionX_UIKit import T
from InstructionX_UIKit.components import Button, Card, CheckBox, Dialog

from .compare_dialog import size_dialog
from .controls import Caption
from .exclusion_panel import ExclusionPanel

# ===== 布局常量 =====
SCROLL_MIN_HEIGHT = 216
PREFERRED_WIDTH = 846
PREFERRED_HEIGHT = 566


class FileTypeDialog(Dialog):
    """独立打开时默认全选，主工作区可提供已识别类型或上次筛选。"""

    def __init__(
        self, tr: Callable[..., str], extension_counts: dict[str, int],
        parent=None, *, recognized: set[str] | None = None, selected: set[str] | None = None,
        files: list[str] | None = None, patterns: tuple[str, ...] = (),
    ) -> None:
        """按扩展名计数构建粗选，支持源码预设和恢复上次选择。"""
        super().__init__(parent, title=tr("file_type", "title"),
                         ok_text=tr("dialog", "ok"), cancel_text=tr("dialog", "cancel"))
        self._tr = tr
        self._boxes: dict[str, CheckBox] = {}
        self._counts = extension_counts
        self._recognized = set(extension_counts) & (recognized or set())
        self._summary = Caption(self, 13, "primary", 600)
        self._summary.setWordWrap(True)
        self.exclusions = ExclusionPanel(tr, files, patterns, self) if files is not None else None
        self.set_content(self._build_content(extension_counts))
        self.select(set(extension_counts) if selected is None else selected)
        if self.exclusions is not None:
            size_dialog(self, PREFERRED_WIDTH, PREFERRED_HEIGHT)

    def selected_extensions(self) -> set[str]:
        """
        用户勾选的扩展名集合

        Returns:
            扩展名集合（含 "" 表示无扩展名）
        """
        return {ext for ext, box in self._boxes.items() if box.isChecked()}

    def selected_patterns(self) -> tuple[str, ...]:
        """仅在已确认时读取最近一次通过校验的排除项目。"""
        return self.exclusions.patterns if self.exclusions else ()

    def _build_content(self, extension_counts: dict[str, int]) -> QWidget:
        content = QWidget(self)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 0, 0)
        hint = Caption(content)
        hint.setText(self._tr("file_type", "hint"))
        hint.setWordWrap(True)
        layout.addWidget(hint)
        row = QHBoxLayout()
        row.setSpacing(T("layout.gutter"))
        types = Card(self._tr("file_type", "types"), parent=content)
        types.body_layout().addLayout(self._build_button_row(types))
        types.body_layout().addWidget(self._build_scroll(types, extension_counts), 1)
        row.addWidget(types, 1)
        if self.exclusions is not None:
            self.exclusions.changed.connect(self._refresh)
            row.addWidget(self.exclusions, 1)
        layout.addLayout(row, 1)
        layout.addWidget(self._summary)
        return content

    def _build_button_row(self, parent: QWidget) -> QHBoxLayout:
        """全选/清空按钮行"""
        row = QHBoxLayout()
        self._source_button = Button(self._tr("file_type", "recognized"), parent=parent)
        self._source_button.clicked.connect(lambda: self.select(self._recognized))
        self._source_button.setEnabled(bool(self._recognized))
        row.addWidget(self._source_button)
        select_all = Button(self._tr("file_type", "select_all"), parent=parent)
        clear_all = Button(self._tr("file_type", "clear_all"), variant="text", parent=parent)
        select_all.clicked.connect(lambda: self._set_all(True))
        clear_all.clicked.connect(lambda: self._set_all(False))
        row.addWidget(select_all)
        row.addWidget(clear_all)
        row.addStretch(1)
        return row

    def _build_scroll(
        self, parent: QWidget, extension_counts: dict[str, int]
    ) -> QScrollArea:
        """复选框滚动区：按文件数降序、扩展名升序排列"""
        scroll = QScrollArea(parent)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setMinimumHeight(SCROLL_MIN_HEIGHT)
        inner = QWidget(scroll)
        box_layout = QVBoxLayout(inner)
        ordered = sorted(extension_counts.items(), key=lambda kv: (-kv[1], kv[0]))
        for extension, count in ordered:
            box = CheckBox(self._item_text(extension, count), checked=True, parent=inner)
            self._boxes[extension] = box
            box.toggled.connect(self._refresh)
            box_layout.addWidget(box)
        box_layout.addStretch(1)
        scroll.setWidget(inner)
        return scroll

    def _item_text(self, extension: str, count: int) -> str:
        """复选框文案：扩展名（无扩展名显示占位文案）+ 文件计数"""
        label = extension if extension else self._tr("file_type", "no_extension")
        return self._tr("file_type", "item", ext=label, count=count)

    def _set_all(self, checked: bool) -> None:
        """全选/清空（槽函数，仅批量设置复选框状态）"""
        self.select(set(self._boxes) if checked else set())

    def select(self, selected: set[str]) -> None:
        """按预设或上次选择勾选扩展名，只刷新一次摘要。"""
        for ext, box in self._boxes.items():
            with QSignalBlocker(box):
                box.setChecked(ext in selected)
        self._refresh()

    def _refresh(self) -> None:
        """禁止以零选择替换当前项目。"""
        selected = self.selected_extensions()
        error = self.exclusions.error if self.exclusions else ""
        counts = self.exclusions.counts if self.exclusions else {}
        total = sum(self._counts[ext] for ext in selected)
        excluded = sum(counts.get(ext, 0) for ext in selected)
        left = total - excluded
        self.ok_button().setEnabled(not error and left > 0)
        if error:
            label = error
        elif not selected or not left:
            label = self._tr("file_type", "empty_filter" if selected else "need_one")
        elif self.exclusions:
            label = self._tr("file_type", "filtered", types=len(selected), excluded=excluded, remaining=left)
        else:
            label = self._tr("file_type", "summary", types=len(selected), files=total)
        self._summary.setText(label)
