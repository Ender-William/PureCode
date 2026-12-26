"""管理当前项目的交互决定和一次检查的可见性。"""

from PySide6.QtCore import QObject, QSignalBlocker, Signal
from PySide6.QtWidgets import QDialog

from InstructionX_UIKit.components import Message

from ..function.comparison import Comparison
from ..function.manifest import Choice, Entry, Manifest, ReviewOptions
from .compare_dialog import CompareDialog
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
        self._panel.review.decisions.preview.connect(self.compare)
        self._panel.review.files.activated.connect(self.compare)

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

    def compare(self, entry: Entry) -> None:
        """核对本次快照，用户确认后合并两个设置并只发起一次重新检查。"""
        if not entry or entry.source.issue:
            Message.warning(self._panel, self._tr("review", "source_issue"))
            return
        if entry.is_empty_file:
            Message.info(self._panel, self._tr("review", "empty_source"))
            return
        model = Comparison(entry, self._panel.is_remove_blank_lines())
        dialog = CompareDialog(self._tr, model, self._panel)
        try:
            if dialog.exec() == QDialog.DialogCode.Accepted:
                choice, remove_blank = dialog.options()
                with QSignalBlocker(self._panel):
                    self._panel._blank_switch.setChecked(remove_blank)
                self._change(entry.path, choice)
        finally:
            dialog.deleteLater()

    def reset(self) -> None:
        """切换项目时释放正文和人工例外。"""
        self.choices.clear()
        self.invalidate()

    def invalidate(self) -> None:
        """放弃已失效的检查结果，保留本项目已明确设置的逐文件选择。"""
        self.report = None
        self._panel.recheck.hide()
        self._panel.show_review()
        self._panel.review.display(None)
        self._panel.reset_progress()

    def show(self, report: Manifest, requested_export: bool) -> bool:
        """渲染结果，仅在没有问题且原操作为导出时继续进入保存对话框。"""
        self.report = report
        self._panel.show_review()
        self._panel.review.display(report)
        self._panel.recheck.show()
        self._panel.reset_progress()
        summary = report.summary()
        self._record_counts(summary, report.empty_files)
        if not summary["included"]:
            self.warn_no_content()
            return False
        if requested_export and summary["flagged"]:
            Message.info(self._panel, self._tr("review", "confirm"))
            return False
        return requested_export

    def _record_counts(self, summary: dict, empty: int) -> None:
        count, skipped = summary["included"], summary["skipped"]
        if empty:
            self._panel.record("review", "complete_empty", count=count, skipped=skipped, empty=empty)
        else:
            self._panel.record("review", "complete", count=count, skipped=skipped)

    def warn_no_content(self) -> None:
        """整批源文件为空时提示补充内容并复查，其他情况仍指引核对处理选项。"""
        all_empty = bool(self.report and self.report.entries and self.report.empty_files == len(self.report.entries))
        Message.warning(self._panel, self._tr("review", "all_empty" if all_empty else "none"))

    def set_enabled(self, idle: bool, selected: bool) -> None:
        """忙碌时冻结筛选与处理方式，空选择时禁用检查。"""
        self._panel.options.setEnabled(idle)
        self._panel.review.setEnabled(idle and selected)
        self._panel.recheck.setEnabled(idle and selected)
