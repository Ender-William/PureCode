"""复用宿主 UIKit 令牌和 Iconoir 图标，主题切换时同步刷新。"""

from html import escape

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QLabel, QSizePolicy

from InstructionX_UIKit import T, ThemeManager
from InstructionX_UIKit.components import Button, IconButton, LineEdit
from InstructionX_UIKit.icons import get_icon, get_pixmap

ICON_SIZE = 16
SMALL_ICON = 14


class Tool(Button):
    """带主题图标的 UIKit 按钮，可直接绑定已有的 QAction。"""

    def __init__(self, icon: str, parent=None, variant: str = "default", size: str = "md") -> None:
        """按 Iconoir 名称取图标，沿用 UIKit 变体和高度。"""
        super().__init__(variant=variant, size=size, parent=parent)
        self._name = icon
        self._icon_size = SMALL_ICON if size == "sm" else ICON_SIZE
        self.setIconSize(QSize(self._icon_size, self._icon_size))
        self.setAutoDefault(False)
        ThemeManager.instance().theme_changed.connect(self._refresh)
        self._refresh()

    def _refresh(self) -> None:
        """主操作和次操作分别取对比色。"""
        color = "color.on.primary" if self.variant() == "primary" else "color.text.secondary"
        self.setIcon(get_icon(self._name, self._icon_size, color=T(color)))

    def bind(self, action: QAction) -> None:
        """关联动作，跟随文字与可用状态变化。"""
        self._action = action
        self.clicked.connect(action.trigger)
        action.changed.connect(self._sync)
        self._sync()

    def _sync(self) -> None:
        self.setText(self._action.text())
        self.setEnabled(self._action.isEnabled())


class IconTool(IconButton):
    """仅显示图标的方形工具按钮，悬停与读屏均可获知用途。"""

    def __init__(self, icon: str, parent=None) -> None:
        super().__init__(shape="circle", parent=parent)
        self._name = icon
        ThemeManager.instance().theme_changed.connect(self._refresh)
        self._refresh()

    def _refresh(self) -> None:
        self.setIcon(get_icon(self._name, self.iconSize().width(), color=T("color.text.secondary")))

    def describe(self, text: str) -> None:
        """同步鼠标悬停和辅助技术的操作名称。"""
        self.setToolTip(text)
        self.setAccessibleName(text)


class Search(LineEdit):
    """带搜索图标和清空按钮的查询框。"""

    def __init__(self, parent=None) -> None:
        super().__init__(clearable=True, parent=parent)
        self.setMinimumWidth(0)
        ThemeManager.instance().theme_changed.connect(self._refresh)
        self._refresh()

    def _refresh(self) -> None:
        self.set_prefix_icon(get_icon("search", SMALL_ICON, color=T("color.text.secondary")))


class Glyph(QLabel):
    """自适应主题的单色图形标记。"""

    def __init__(self, icon: str, size: int, parent=None, token: str = "color.primary") -> None:
        super().__init__(parent)
        self._spec = (icon, size, token)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ThemeManager.instance().theme_changed.connect(self._refresh)
        self._refresh()

    def _refresh(self) -> None:
        icon, size, token = self._spec
        self.setPixmap(get_pixmap(icon, size, color=T(token)))


class Caption(QLabel):
    """纯文本标签，限定局部字级和颜色，不覆盖子控件的 UIKit 样式。"""

    def __init__(self, parent=None, size: int = 13, tone: str = "text.secondary",
                 weight: int = 400, centered: bool = False) -> None:
        super().__init__(parent)
        self._appearance = (size, tone, weight)
        self.setTextFormat(Qt.TextFormat.PlainText)
        if centered:
            self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ThemeManager.instance().theme_changed.connect(self._refresh)
        self._refresh()

    def _refresh(self) -> None:
        size, tone, weight = self._appearance
        self.setStyleSheet(f"color:{T('color.' + tone)};font-size:{size}px;font-weight:{weight};"
                           "background:transparent;border:0;padding:0;")


class Elided(Caption):
    """随容器宽度省略中间内容，悬停显示完整文件名或路径。"""

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._full_text = ""
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

    def display(self, text: str) -> None:
        """以纯文本展示完整内容，避免超长路径挤压相邻按钮。"""
        self._full_text = text
        self.setToolTip(escape(text))
        self._elide()

    def resizeEvent(self, event) -> None:
        """宽度变化时重新计算省略位置。"""
        super().resizeEvent(event)
        self._elide()

    def _elide(self) -> None:
        self.setText(self.fontMetrics().elidedText(
            self._full_text, Qt.TextElideMode.ElideMiddle, max(self.width(), 1)))
