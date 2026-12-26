"""在当前未保存表单上试跑小样例，输入与结果仅存在于本次对话框。"""

from typing import Callable

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from InstructionX_UIKit.code_editor import CodeEditor, language_for_file
from InstructionX_UIKit.components import Card, Dialog, Switch

from ..function.comparison import SAMPLE_CHARS, example_for, try_rule
from .compare_dialog import size_dialog
from .controls import Caption

TRIAL_DELAY_MS = 180
TRIAL_WIDTH = 980
TRIAL_HEIGHT = 570


class RuleTrial(Dialog):
    """左侧输入样例，右侧只读展示与导出完全相同的净化结果。"""

    def __init__(self, tr: Callable, rule: dict, parent=None) -> None:
        super().__init__(parent, title=tr("language", "trial"),
                         ok_text=tr("compare", "close"), show_cancel=False)
        self._tr = tr
        self._rule = rule
        self._status = Caption(self)
        self._switch = Switch(size="sm", parent=self)
        self._input = self._editor()
        self._result = self._editor()
        self._result.set_readonly(True)
        self.set_content(self._build())
        self._input.set_text(example_for(rule))
        self._timer = QTimer(self, interval=TRIAL_DELAY_MS, singleShot=True)
        self._timer.timeout.connect(self._refresh)
        self._input.text_edited.connect(self._timer.start)
        self._switch.toggled.connect(self._refresh)
        self._refresh()
        size_dialog(self, TRIAL_WIDTH, TRIAL_HEIGHT)

    def _editor(self) -> CodeEditor:
        editor = CodeEditor(self)
        editor.set_minimap_visible(False)
        editor.set_completion_enabled(False)
        extension = self._rule["extensions"][0].lstrip(".")
        editor.set_language(language_for_file(f"example.{extension}"))
        return editor

    def _build(self) -> QWidget:
        body = QWidget(self)
        layout = QVBoxLayout(body)
        bar = QHBoxLayout()
        bar.addWidget(self._status, 1)
        blank = Caption(body)
        blank.setText(self._tr("settings", "remove_blank_lines"))
        self._switch.setAccessibleName(blank.text())
        bar.addWidget(self._switch)
        bar.addWidget(blank)
        layout.addLayout(bar)
        editors = QHBoxLayout()
        for key, editor in (("sample", self._input), ("result", self._result)):
            card = Card(self._tr("language", key), parent=body)
            card.set_widget(editor)
            editors.addWidget(card, 1)
        layout.addLayout(editors, 1)
        return body

    def _refresh(self) -> None:
        """按最后一次编辑合并更新，超出预算时移除过期结果。"""
        self._timer.stop()
        sample = self._input.text()
        if len(sample) > SAMPLE_CHARS:
            self._status.setText(self._tr("language", "sample_limit", count=SAMPLE_CHARS))
            self._result.set_text("")
            return
        result = try_rule(self._rule, sample, self._switch.isChecked())
        message = self._tr("compare", "uncertain") if result.uncertain else self._tr("language", "demo")
        self._status.setText(message)
        self._result.set_text(result.code)
