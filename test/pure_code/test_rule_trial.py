"""使用未保存规则试跑，不访问项目或保存私有规则。"""

from pathlib import Path
from unittest.mock import patch

import pytest
from PySide6.QtTest import QTest

from pure_code.function.comparison import SAMPLE_CHARS, try_rule
from pure_code.function.rule_store import RuleStore
from pure_code.ui.language_dialog import LanguageDialog, Message
from pure_code.ui.rule_trial import TRIAL_DELAY_MS, RuleTrial

PLUGIN_DIR = Path(__file__).resolve().parents[2] / "pure-code"


def test_try_unsaved_rule(widget):
    """草稿修改即时生效，同时确保原存储仍采用旧规则。"""
    store = RuleStore(PLUGIN_DIR)
    dialog = LanguageDialog(widget._tr, store, widget)
    dialog._list.setCurrentRow(0)
    dialog._line_edit.setText("##")
    with patch.object(RuleTrial, "exec", _exercise_trial):
        dialog._trial()
    assert not store.is_overridden("Python") and dialog._dirty()


def _exercise_trial(trial):
    """在试跑弹窗关闭前完成编辑和即时刷新。"""
    assert trial._rule["line_comments"] == ["##"]
    trial._input.set_text("x = 1 # remains ## discard\n\nnext()")
    trial._input.text_edited.emit()
    QTest.qWait(TRIAL_DELAY_MS * 2)
    assert trial._result.text() == "x = 1 # remains\n\nnext()"
    trial._switch.click()
    assert trial._result.text() == "x = 1 # remains\nnext()"


def test_invalid_form_never_opens_trial(widget):
    """试跑失败不改变输入。"""
    dialog = LanguageDialog(widget._tr, RuleStore(PLUGIN_DIR), widget)
    dialog._on_add()
    dialog._block_edit.setText("/*")
    with patch.object(RuleTrial, "exec") as show, patch.object(Message, "warning") as warn:
        dialog._trial_button.click()
    warn.assert_called_once()
    show.assert_not_called()
    assert dialog._block_edit.text() == "/*"


def test_large_trial_and_damaged_syntax(widget):
    """超长样例清除旧输出，无法解析时保留样例并提示。"""
    rule = RuleStore(PLUGIN_DIR).rule_for_extension("py")
    trial = RuleTrial(widget._tr, rule, widget)
    trial._input.set_text("print(")
    trial._refresh()
    assert trial._result.text() == "print("
    assert trial._status.text() == widget._tr("compare", "uncertain")
    raw = "x\n" * SAMPLE_CHARS
    trial._input.set_text(raw)
    trial._refresh()
    assert trial._result.text() == ""
    with pytest.raises(ValueError):
        try_rule(rule, raw, True)
