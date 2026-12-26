"""项目导航和打开项目之前的起始页。"""

from pathlib import Path
from typing import Callable

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from InstructionX_UIKit import T
from InstructionX_UIKit.components import Card

from .controls import Caption, Elided, Glyph, Tool

BRAND_PATH = Path(__file__).resolve().parents[1] / "icons" / "icon.svg"
BRAND_SIZE = 38
HERO_SIZE = 68
STEP_ICON = 26
STEP_WIDTH = 750
STEP_HEIGHT = 124
STEPS = (("files", "folder"), ("review", "clipboard-check"), ("word", "multiple-pages"))


def _logo(parent: QWidget, size: int) -> QLabel:
    """使用插件原生矢量标识，在高 DPI 设备上按屏幕比例取样。"""
    label = QLabel(parent)
    label.setPixmap(QIcon(str(BRAND_PATH)).pixmap(size, size))
    label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    return label


class ProjectHeader(QWidget):
    """左侧显示身份与当前项目，右侧集中常用命令。"""

    def __init__(self, tr: Callable, actions: dict, parent=None) -> None:
        super().__init__(parent)
        self._tr = tr
        self._root = ""
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(T("layout.inline.gap"))
        row.addWidget(_logo(self, BRAND_SIZE))
        self._name = Caption(self, 19, "text.primary", 650)
        self._name.setText("PureCode")
        self._project = Elided(self, 12)
        brand = QVBoxLayout()
        brand.setSpacing(0)
        brand.addWidget(self._name)
        brand.addWidget(self._project)
        row.addLayout(brand, 1)
        self._buttons(actions, row)

    def _buttons(self, actions: dict, row: QHBoxLayout) -> None:
        """动作由上层状态机控制。"""
        self.cancel = Tool("xmark", self, size="lg")
        self.cancel.hide()
        row.addWidget(self.cancel)
        self.rules = Tool("code-brackets", self, "text", "lg")
        self.plans = Tool("bookmark", self, "text", "lg")
        row.addWidget(self.plans)
        self.open = Tool("folder", self, size="lg")
        self.export = Tool("download", self, "primary", "lg")
        for button, key in ((self.rules, "language_settings"), (self.open, "select_dir"),
                            (self.export, "start_export")):
            button.bind(actions[key])
            row.addWidget(button)

    def set_project(self, root: str | None) -> None:
        """打开项目后保留项目名并悬停显示完整目录。"""
        self._root = root or ""
        self.plans.setVisible(bool(root))
        self.plans.setText(self._tr("project", "title"))
        self.open.setVisible(bool(root))
        self.export.setVisible(bool(root))
        self._project.display(self._root or self._tr("workspace", "subtitle"))


class Welcome(QWidget):
    """首次使用页，把主要入口和本机处理说明放到用户视线中心。"""

    def __init__(self, tr: Callable, action, parent=None) -> None:
        super().__init__(parent)
        self._tr = tr
        self._labels = {}
        self.open = Tool("folder-plus", self, "primary", "lg")
        self.open.bind(action)
        self._layout = QVBoxLayout(self)
        self._layout.setSpacing(T("space.3"))
        self._layout.addStretch(2)
        self._layout.addWidget(Glyph("submit-document", HERO_SIZE))
        self._layout.addWidget(self._label("intro", 23, True))
        self._layout.addWidget(self._label("intro_hint", 14))
        self._layout.addSpacing(T("space.2"))
        self._layout.addWidget(self.open, 0, Qt.AlignmentFlag.AlignCenter)
        self.resume = Tool("clock-rotate-right", self, "text")
        self._layout.addWidget(self.resume, 0, Qt.AlignmentFlag.AlignCenter)
        self._layout.addSpacing(T("space.6"))
        self._steps()
        self._layout.addStretch(3)
        self._layout.addWidget(self._label("private", 12))

    def _label(self, key: str, size: int, strong: bool = False) -> Caption:
        label = Caption(self, size, "text.primary" if strong else "text.secondary",
                        600 if strong else 400, centered=True)
        label.setWordWrap(True)
        self._labels[key] = label
        return label

    def _steps(self) -> None:
        """三栏短说明保持等宽和对齐。"""
        strip = QWidget(self)
        strip.setMaximumWidth(STEP_WIDTH)
        row = QHBoxLayout(strip)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(T("layout.gutter"))
        for name, icon in STEPS:
            card = Card(parent=strip)
            card.setMinimumHeight(STEP_HEIGHT)
            layout = card.body_layout()
            layout.addWidget(Glyph(icon, STEP_ICON))
            layout.addWidget(self._label("step_" + name, 14, True))
            layout.addWidget(self._label("step_" + name + "_hint", 12))
            row.addWidget(card, 1)
        aligned = QHBoxLayout()
        aligned.addStretch(1)
        aligned.addWidget(strip, 9)
        aligned.addStretch(1)
        self._layout.addLayout(aligned)

    def recent(self, root: str) -> None:
        """只在存在上次保存的选择时显示继续操作。"""
        self.resume.setVisible(bool(root))
        name = self.resume.fontMetrics().elidedText(Path(root).name, Qt.TextElideMode.ElideMiddle, STEP_WIDTH // 3)
        self.resume.setText(self._tr("project", "continue_last", name=name))

    def retranslate(self) -> None:
        """重取起始页文案。"""
        for key, label in self._labels.items():
            label.setText(self._tr("workspace", key))
