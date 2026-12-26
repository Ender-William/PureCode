"""
PureCode 文件类型粗选对话框

选择项目目录并完成扫描后弹出：列出检测到的全部扩展名（含文件计数）
复选框，默认全选；用户确认后按所选类型过滤加载文件树。
"""

from typing import Callable

from PySide6.QtCore import QSignalBlocker
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from InstructionX_UIKit.components import Button, CheckBox, Dialog

from .controls import Caption

# ===== 布局常量 =====
SCROLL_MIN_HEIGHT = 240


class FileTypeDialog(Dialog):
    """扩展名粗选对话框（复选框 + 计数，默认全选）"""

    def __init__(
        self,
        tr: Callable[..., str],
        extension_counts: dict[str, int],
        parent=None, *, recognized: set[str] | None = None, selected: set[str] | None = None,
    ) -> None:
        """
        Args:
            tr: 取词函数 (group, key, **params) -> str
            extension_counts: 扩展名 → 文件数（"" 表示无扩展名）
            parent: 父控件
        """
        super().__init__(parent, title=tr("file_type", "title"),
                         ok_text=tr("dialog", "ok"), cancel_text=tr("dialog", "cancel"))
        self._tr = tr
        self._boxes: dict[str, CheckBox] = {}
        self._counts = extension_counts
        self._recognized = set(extension_counts) & (recognized or set())
        self._summary = Caption(self, 12)
        self.set_content(self._build_content(extension_counts))
        self.select(set(extension_counts) if selected is None else selected)

    def selected_extensions(self) -> set[str]:
        """
        用户勾选的扩展名集合

        Returns:
            扩展名集合（含 "" 表示无扩展名）
        """
        return {ext for ext, box in self._boxes.items() if box.isChecked()}

    def _build_content(self, extension_counts: dict[str, int]) -> QWidget:
        """组装说明、全选/清空按钮与复选框滚动区"""
        content = QWidget(self)
        layout = QVBoxLayout(content)
        hint = QLabel(self._tr("file_type", "hint"), content)
        hint.setWordWrap(True)
        layout.addWidget(hint)
        layout.addLayout(self._build_button_row(content))
        layout.addWidget(self._build_scroll(content, extension_counts), 1)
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
        self.ok_button().setEnabled(bool(selected))
        count = sum(self._counts[ext] for ext in selected)
        label = (self._tr("file_type", "summary", types=len(selected), files=count)
                 if selected else self._tr("file_type", "need_one"))
        self._summary.setText(label)
