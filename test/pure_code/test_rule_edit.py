"""语言编辑器冲突、重命名、未保存保护及另存副本。"""

from pathlib import Path
from unittest.mock import patch

import pytest
from PySide6.QtWidgets import QDialog

from pure_code.function.rule_edit import RuleConflict
from pure_code.function.rule_store import RuleStore
from pure_code.ui.language_dialog import Dialog, LanguageDialog, Message

PLUGIN_DIR = Path(__file__).resolve().parents[2] / "pure-code"

DSL = {"name": "DSL", "extensions": ["dsl"], "line_comments": ["%"]}


@pytest.fixture
def editor(widget):
    """独立内存规则编辑器。"""
    store = RuleStore(PLUGIN_DIR)
    store.save_user_rule(DSL)
    dialog = LanguageDialog(widget._tr, store, widget)
    dialog._reload_list("DSL")
    return dialog


def _confirm(editor, discard):
    """选择真正的非阻塞确认弹窗。"""
    prompt = next(d for d in editor.findChildren(Dialog) if d.isVisible())
    (prompt.ok_button() if discard else prompt.cancel_button()).click()


def test_reselect_after_add(editor):
    """进入添加后没有残留 currentItem，可重新选中同一行。"""
    row = editor._list.currentRow()
    editor._on_add()
    assert editor._selected_name() is None and editor._name_edit.text() == ""
    editor._list.setCurrentRow(row)
    assert editor._selected_name() == "DSL" and editor._line_edit.text() == "%"


@pytest.mark.parametrize("name,ext,winner", [
    ("python", "new", "Python"), ("DSL", ".abc", "DSL"), ("test", "PY", "Python"),
])
def test_conflicts_never_clobber(editor, name, ext, winner):
    """同名和扩展名冲突均提示实际生效的规则。"""
    editor._on_add()
    before = editor._store.effective_rules()
    with patch.object(Message, "warning") as notify:
        assert not editor._save_rule({**DSL, "name": name, "extensions": [ext]})
        assert winner in notify.call_args.args[1]
    assert editor._store.effective_rules() == before


def test_rename_then_save_as(editor):
    """改名只写一次并保留优先级，另存为使用独立后缀。"""
    store = editor._store
    with patch.object(store, "_persist_overrides", wraps=store._persist_overrides) as write:
        editor._name_edit.setText("DSL 2")
        editor._save_button.click()
        assert write.call_count == 1
    assert not store.is_overridden("DSL") and store.rule_for_extension("dsl")["name"] == "DSL 2"
    editor._copy_button.click()
    assert not editor._extensions_edit.text() and editor._line_edit.text() == "%"
    editor._name_edit.setText("DSL 3")
    editor._extensions_edit.setText("dsl3")
    editor._save_button.click()
    assert store.is_overridden("DSL 2") and store.is_overridden("DSL 3")


def test_reject_or_switch_guard(editor):
    """取消放弃时保留修改，确认放弃只切换表单。"""
    editor._line_edit.setText("!")
    editor._list.setCurrentRow(0)
    _confirm(editor, False)
    assert editor._selected_name() == "DSL" and editor._line_edit.text() == "!"
    editor._list.setCurrentRow(0)
    _confirm(editor, True)
    assert editor._selected_name() == "Python" and editor._line_edit.text() == "#"
    assert editor._store.rule_for_extension("dsl")["line_comments"] == ["%"]
    editor._line_edit.setText("##")
    editor.reject()
    _confirm(editor, False)
    assert editor._dirty()


def test_accept_saves_or_stays(editor):
    """无效表单无法关闭，修正后确定触发保存。"""
    editor._line_edit.clear()
    editor.ok_button().click()
    assert editor.result() != QDialog.DialogCode.Accepted
    editor._line_edit.setText("!")
    editor.ok_button().click()
    assert editor.result() == QDialog.DialogCode.Accepted
    assert editor._store.rule_for_extension("dsl")["line_comments"] == ["!"]


def test_rename_storage_error_is_atomic(editor):
    """失败时仍然只有原规则，内置规则不允许改名。"""
    store = editor._store
    with pytest.raises(RuleConflict):
        store.save_edit({**DSL, "name": "X"}, "Python")
    with patch.object(store, "_persist_overrides", side_effect=RuntimeError("fail")):
        with pytest.raises(RuntimeError):
            store.save_edit({**DSL, "name": "X"}, "DSL")
    assert store.is_overridden("DSL") and not store.is_overridden("X")
