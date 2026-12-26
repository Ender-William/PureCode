"""管理当前项目的交互决定和一次检查的可见性。"""

from PySide6.QtCore import QObject, Signal

from InstructionX_UIKit.components import Message

from ..function.manifest import Choice, Manifest, ReviewOptions
from .settings_panel import SettingsPanel


class ReviewSession(QObject):
    """负责取舍、刷新请求及结果提示的视图适配，不读写项目文件。"""

    requested = Signal()

    def __init__(self, panel: SettingsPanel, tr, parent=None) -> None:
        super().__init__(parent)
        self._panel = panel
        self._tr = tr
        self.report: Manifest | None = None
        self.choices: dict[str, Choice] = {}
        self._panel.review.check.clicked.connect(self.requested)
        self._panel.recheck.clicked.connect(self.requested)
        self._panel.review.decisions.changed.connect(self._change)
        self._panel.options_changed.connect(self.invalidate)

    def options(self) -> ReviewOptions:
        """复制当前文件决定，工作线程不再访问视图。"""
        return ReviewOptions(self._panel.is_keep_unmatched(), self._panel.is_remove_blank_lines(),
                             dict(self.choices))

    def _change(self, path: str, choice: Choice) -> None:
        """重新检查时保留表格焦点，失败则清除过时结果。"""
        if choice == Choice():
            self.choices.pop(path, None)
        else:
            self.choices[path] = choice
        self.report = None
        self.requested.emit()

    def reset(self) -> None:
        """切换项目时释放正文和人工例外。"""
        self.choices.clear()
        self.invalidate()

    def invalidate(self) -> None:
        """放弃已失效的检查结果，保留本项目已明确设置的逐文件选择。"""
        self.report = None
        self._panel.recheck.hide()
        self._panel.review.display(None)
        self._panel.reset_progress()

    def show(self, report: Manifest, requested_export: bool) -> bool:
        """渲染结果，仅在没有问题且原操作为导出时继续进入保存对话框。"""
        self.report = report
        self._panel.review.display(report)
        self._panel.recheck.show()
        self._panel.reset_progress()
        summary = report.summary()
        self._panel.append_log(self._tr("review", "complete", count=summary["included"],
                                        skipped=summary["skipped"]))
        if not summary["included"]:
            Message.warning(self._panel, self._tr("review", "none"))
            return False
        if requested_export and summary["flagged"]:
            Message.info(self._panel, self._tr("review", "confirm"))
            return False
        return requested_export

    def set_enabled(self, idle: bool, selected: bool) -> None:
        """忙碌时冻结筛选与处理方式，空选择时禁用检查。"""
        self._panel.options.setEnabled(idle)
        self._panel.review.setEnabled(idle and selected)
        self._panel.recheck.setEnabled(idle and selected)
