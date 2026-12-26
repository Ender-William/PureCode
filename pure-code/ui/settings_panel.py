"""右侧文档工作区。处理选项和日志保持可访问，主要空间留给检查结果。"""

from typing import Callable

from PySide6.QtCore import QSignalBlocker, Signal
from PySide6.QtWidgets import QHBoxLayout, QPlainTextEdit, QStackedWidget, QWidget

from InstructionX_UIKit import T
from InstructionX_UIKit.components import Card, ProgressBar, Spinner, Switch

from .controls import Caption, Elided, IconTool, Tool
from .review_panel import ReviewPanel

LOG_BLOCKS = 600
BAR_WIDTH = 122


class SettingsPanel(Card):
    """提供清单、全局清理开关、后台任务反馈和可切换日志。"""

    options_changed = Signal()

    def __init__(self, tr: Callable[..., str], parent=None) -> None:
        super().__init__(parent=parent)
        self._tr = tr
        self.review = ReviewPanel(tr, self)
        self.pages = QStackedWidget(self)
        self.pages.addWidget(self.review)
        self._keep_label = Caption(self)
        self._keep_switch = Switch(checked=True, size="sm", parent=self)
        self._blank_label = Caption(self)
        self._blank_switch = Switch(checked=True, size="sm", parent=self)
        self.recheck = IconTool("refresh", self)
        self._progress_label = Elided(self, 12)
        self._progress_bar = ProgressBar(0, parent=self)
        self._log_toggle = Tool("terminal", self, "text", "sm")
        self._log_view = QPlainTextEdit(self)
        self._build_ui()
        self.retranslate()

    def _build_ui(self) -> None:
        """合并低频操作，仅在请求查看时展开完整日志。"""
        self._status: tuple[str, str, dict] | None = None
        self._build_tools()
        self.options = QWidget(self)
        self._build_switches()
        self.body_layout().addWidget(self.options)
        self.body_layout().addWidget(self.pages, 1)
        self.body_layout().addLayout(self._status_row())
        self._log_view.setReadOnly(True)
        self._log_view.setMaximumBlockCount(LOG_BLOCKS)
        self.pages.addWidget(self._log_view)
        self._log_toggle.setCheckable(True)
        self._log_toggle.toggled.connect(self._select_page)

    def _select_page(self, logs: bool) -> None:
        """日志和检查清单共用空间，避免小窗口中的表格被压缩。"""
        self.set_title(self._tr("settings", "log_title") if logs else self._tr("review", "title"))
        self.pages.setCurrentWidget(self._log_view if logs else self.review)
        self._log_toggle.setText(self._tr("workspace", "back" if logs else "logs"))

    def show_review(self) -> None:
        """检查结果变化后展示清单，并保留可回看的日志。"""
        self._log_toggle.setChecked(False)

    def _build_tools(self) -> None:
        self.tools = QWidget(self)
        self.template = Tool("page-edit", self.tools, "text")
        self.preview = Tool("page-search", self.tools, "text")
        row = QHBoxLayout(self.tools)
        row.setSpacing(T("space.1"))
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.template)
        row.addWidget(self.preview)
        row.addWidget(self.recheck)
        self.recheck.hide()
        self.set_extra(self.tools)

    def _build_switches(self) -> None:
        row = QHBoxLayout(self.options)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(T("layout.inline.gap"))
        for label, switch in ((self._blank_label, self._blank_switch), (self._keep_label, self._keep_switch)):
            row.addWidget(switch)
            row.addWidget(label)
            switch.toggled.connect(self.options_changed)
        row.addStretch(1)

    def _status_row(self) -> QHBoxLayout:
        row = QHBoxLayout()
        self._spinner = Spinner("sm", parent=self)
        self._spin(False)
        row.addWidget(self._spinner)
        row.addWidget(self._progress_label, 1)
        self._progress_bar.setFixedWidth(BAR_WIDTH)
        self._progress_bar.hide()
        row.addWidget(self._progress_bar)
        row.addWidget(self._log_toggle)
        return row

    def is_keep_unmatched(self) -> bool:
        """返回无匹配规则时是否保留可读文件。"""
        return self._keep_switch.isChecked()

    def is_remove_blank_lines(self) -> bool:
        """返回是否移除可安全删除的空白行。"""
        return self._blank_switch.isChecked()

    def set_options(self, keep_unmatched: bool, remove_blank_lines: bool) -> None:
        """恢复项目开关时静默设置，由调用方统一刷新。"""
        with QSignalBlocker(self):
            self._keep_switch.setChecked(keep_unmatched)
            self._blank_switch.setChecked(remove_blank_lines)

    def _spin(self, active: bool) -> None:
        self._spinner.set_spinning(active)
        self._spinner.setVisible(active)

    def waiting(self, key: str) -> None:
        """Word 不提供百分比，等待时使用不定进度，避免虚报完成度。"""
        self.reset_progress()
        self._spin(True)
        self.record("page", key)

    def begin_progress(self) -> None:
        """提交新任务时归零。"""
        self._progress_bar.set_status("normal")
        self._progress_bar.setRange(0, 100)
        self._progress_bar.setValue(0)
        self._progress_bar.show()

    def set_progress(self, done: int, total: int) -> None:
        """按当前任务完成比例显示进度。"""
        if total > 0:
            self._progress_bar.setValue(min(100, 100 * done // total))

    def finish_progress(self, success: bool) -> None:
        """仅完成后填满进度，失败保留已完成的部分。"""
        self._spin(False)
        if success:
            self._progress_bar.setValue(self._progress_bar.maximum())
        self._progress_bar.set_status("success" if success else "error")

    def reset_progress(self) -> None:
        """项目或清单变动后收起旧进度。"""
        self._spin(False)
        self._progress_bar.set_status("normal")
        self._progress_bar.setValue(0)
        self._progress_bar.hide()
        self._status = None
        self._progress_label.display("")

    def append_log(self, text: str) -> None:
        """历史日志保留事件发生时的语言和完整路径。"""
        self._log_view.appendPlainText(text)

    def record(self, group: str, key: str, **params) -> None:
        """同步记录日志并更新当前可重译的进度提示。"""
        self.append_log(self.set_status(group, key, **params))

    def set_status(self, group: str, key: str, **params) -> str:
        """保存摘要取词参数并返回完整文字，切换语言时不改写历史。"""
        self._status = (group, key, params)
        text = self._tr(group, key, **params)
        self._progress_label.display(text)
        return text

    def clear_log(self) -> None:
        """清空历史日志与当前摘要。"""
        self._log_view.clear()
        self.reset_progress()

    def retranslate(self) -> None:
        """刷新开关、进度、清单和日志的可访问文字。"""
        self._keep_label.setText(self._tr("settings", "keep_unmatched"))
        self._blank_label.setText(self._tr("settings", "remove_blank_lines"))
        self._keep_switch.setAccessibleName(self._keep_label.text())
        self._blank_switch.setAccessibleName(self._blank_label.text())
        self._progress_bar.setAccessibleName(self._tr("settings", "progress_title"))
        self._select_page(self._log_toggle.isChecked())
        self._log_view.setAccessibleName(self._tr("settings", "log_title"))
        self.template.setText(self._tr("word", "layout"))
        self.preview.setText(self._tr("word", "preview"))
        self.preview.setToolTip(self._tr("page", "tip"))
        self.recheck.describe(self._tr("workspace", "recheck"))
        if self._status:
            group, key, params = self._status
            self.set_status(group, key, **params)
        self.review.retranslate()
