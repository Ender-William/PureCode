"""语言检索、键盘操作、筛选后草稿保护与长路径提示。"""

from html import escape
from pathlib import Path
from unittest.mock import patch

import pytest
from PySide6.QtCore import QCoreApplication, Qt
from PySide6.QtTest import QTest

from pure_code.function.rule_store import RuleStore
from pure_code.ui.language_dialog import Dialog, LanguageDialog, Message
from pure_code.ui.sort_dialog import SortDialog

PLUGIN_DIR = Path(__file__).resolve().parents[2] / "pure-code"


@pytest.fixture(params=["zh", "en"])
def editor(widget, request, translator):
    """测试真实 UIKit 表单、键盘事件和消息框。"""
    widget._i18n.tr = translator(request.param)
    store = RuleStore(PLUGIN_DIR)
    store.save_user_rule({"name": "App & UI", "extensions": ["view"], "line_comments": ["#"]})
    dialog = LanguageDialog(widget._tr, store, widget)
    dialog.show()
    QCoreApplication.processEvents()
    assert dialog._selected_name() == "Python"
    return dialog


@pytest.mark.parametrize("query,expected", [
    ("  JAVASCRIPT ", "JavaScript"), (".TsX", "TypeScript"), (".ps1", "PowerShell"), ("view", "App & UI"),
])
def test_pick_by_name_or_extension(editor, query, expected):
    """忽略大小写，按回车选择可见项，不触发底部确定。"""
    box = editor._picker.search
    box.setText(query)
    assert editor._selected_name() == "Python"
    QTest.keyClick(box, Qt.Key.Key_Return)
    assert editor.isVisible() and editor._selected_name() == expected
    assert editor._name_edit.text() == expected
    label = editor._list.currentItem()
    assert escape(expected) in label.toolTip()
    assert label.data(Qt.ItemDataRole.UserRole) == expected


def test_empty_and_escape_preserve_draft(editor):
    """无命中行时回车无副作用，首次 Esc 清除检索并保留未保存内容。"""
    box = editor._picker.search
    editor._line_edit.setText("##")
    box.setText("no_such_rule")
    assert editor._picker.empty.isVisible()
    QTest.keyClick(box, Qt.Key.Key_Enter)
    QTest.keyClick(box, Qt.Key.Key_Escape)
    assert not box.text() and editor._list.isVisible()
    assert editor._selected_name() == "Python" and editor._dirty()
    assert editor._line_edit.text() == "##"
    assert editor._store.rule_for_extension("py")["line_comments"] == ["#"]


def test_return_respects_unsaved_confirmation(editor):
    """筛选不自动丢弃修改，选中命中项仍通过原编辑保护。"""
    editor._line_edit.setText("##")
    box = editor._picker.search
    box.setText(".vue")
    with patch.object(Dialog, "confirm") as prompt:
        QTest.keyClick(box, Qt.Key.Key_Return)
        prompt.assert_called_once()
        prompt.call_args.kwargs["on_result"](False)
        assert editor._selected_name() == "Python" and editor._dirty()
        QTest.keyClick(box, Qt.Key.Key_Return)
        assert prompt.call_count == 2
        prompt.call_args.kwargs["on_result"](True)
        assert editor._selected_name() == "Vue" and not editor._dirty()


def test_saved_rename_is_not_hidden(editor):
    """从查询结果重命名后，定位到新语言并能按新名称检索。"""
    box = editor._picker.search
    box.setText("App & UI")
    QTest.keyClick(box, Qt.Key.Key_Return)
    editor._name_edit.setText("Widget DSL")
    with patch.object(Message, "warning"):
        editor._save_button.click()
    assert not box.text() and not editor._list.currentItem().isHidden()
    assert editor._selected_name() == "Widget DSL"
    box.setText("widget")
    assert not editor._list.currentItem().isHidden()


def test_search_empty_message_and_sort_path_details(widget):
    """没有搜索结果和没有风险项分开说明，排序项可完整核对路径。"""
    files = widget._settings_panel.review.files
    files.search.setText("unlisted")
    assert files.table.empty_text() == widget._tr("review", "no_match")
    files.search.clear()
    assert files.table.empty_text() == widget._tr("review", "no_issues")
    path = "src/" + "long/path/" * 12 + "A&B.js"
    dialog = SortDialog(widget._tr, [path], [path], widget)
    item = dialog._list.item(0)
    dialog._list.itemEntered.emit(item)
    assert item.toolTip() == escape(path) and dialog.ordered_files() == [path]
