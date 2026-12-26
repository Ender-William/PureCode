"""验证 UIKit 对话框、表单布局和有效插件语言。"""

import ast
import xml.etree.ElementTree as ET
from pathlib import Path
from string import Formatter
from unittest.mock import patch

import pytest
from PySide6.QtCore import Qt, qInstallMessageHandler
from PySide6.QtWidgets import QPushButton

from InstructionX_UIKit.components import Dialog, Message
from ui.uikit_theme import apply_uikit_theme, current_theme_mode

from pure_code.function.project_scanner import ScanResult
from pure_code.function.rule_store import RuleStore
from pure_code.ui.file_type_dialog import FileTypeDialog
from pure_code.ui.language_dialog import LanguageDialog
from pure_code.ui.sort_dialog import SortDialog

PLUGIN_DIR = Path(__file__).resolve().parents[2] / "pure-code"
CUSTOM = {"name": "Sample", "extensions": ["demo"], "line_comments": ["!"]}


@pytest.fixture
def qt_messages():
    """暂时收集 Qt 诊断，避免仅凭窗体可构造判断布局正常。"""
    messages = []
    previous = qInstallMessageHandler(lambda kind, context, message: messages.append(message))
    try:
        yield messages
    finally:
        qInstallMessageHandler(previous)


@pytest.fixture(params=["en", "zh"])
def tr(request, translator, widget):
    """每种语言均通过主界面的取词路径验证。"""
    widget._i18n.tr = translator(request.param)
    widget._retranslate_ui()
    return widget._tr


def _click(parent, label):
    """按按钮实际文字定位并点击。"""
    button = next(item for item in parent.findChildren(QPushButton) if item.text() == label)
    assert button.isEnabled()
    button.click()


def _visible_dialog(parent):
    """静态对话框由 UIKit 非阻塞打开，检查真实控件而非构造参数。"""
    dialogs = [item for item in parent.findChildren(Dialog) if item.isVisible()]
    assert len(dialogs) == 1
    return dialogs[0]


def test_dialog_titles_and_actions_follow_plugin_language(widget, tr):
    """三个编辑对话框显式使用插件语言的标题与确认、取消按钮。"""
    dialogs = {
        "file_type": FileTypeDialog(tr, {".py": 2, "": 1}, widget),
        "sort": SortDialog(tr, ["a.py"], ["a.py"], widget),
        "language": LanguageDialog(tr, RuleStore(PLUGIN_DIR), widget),
    }
    for group, dialog in dialogs.items():
        assert dialog.title() == tr(group, "title")
        assert dialog.ok_button().text() == tr("dialog", "ok")
        assert dialog.cancel_button().text() == tr("dialog", "cancel")
    assert widget._actions["start_export"].text() == tr("toolbar", "start_export")


def test_language_form_owns_one_layout_and_remains_editable(widget, qt_app, tr, qt_messages):
    """明暗主题切换后检查布局归属、可用性与内置语言名称保护。"""
    previous_theme = current_theme_mode()
    dialog = LanguageDialog(tr, RuleStore(PLUGIN_DIR), widget)
    dialog.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
    dialog.show()
    try:
        for mode in ("dark", "light"):
            apply_uikit_theme(qt_app, mode)
            qt_app.processEvents()
            dialog._list.setCurrentRow(0)
            assert dialog._name_edit.isReadOnly()
            assert dialog._extensions_edit.isEnabled() and dialog._extensions_edit.isVisible()
            assert not dialog._restore_button.isEnabled()
            assert not dialog._delete_button.isEnabled()
    finally:
        dialog.close()
        apply_uikit_theme(qt_app, previous_theme)
    assert not [text for text in qt_messages if "QLayout" in text or "already has a layout" in text]


def test_type_selection_and_sort_controls(widget, tr):
    """类型全选、清空及排序移动、越界、重置均可通过 UIKit 控件操作。"""
    types = FileTypeDialog(tr, {".py": 2, "": 1}, widget)
    assert types.selected_extensions() == {".py", ""}
    _click(types, tr("file_type", "clear_all"))
    assert types.selected_extensions() == set()
    _click(types, tr("file_type", "select_all"))
    types._boxes[""].click()
    assert types.selected_extensions() == {".py"}
    order = ["a.py", "b.py", "c.py"]
    sort = SortDialog(tr, order, order, widget)
    sort._list.setCurrentRow(0)
    _click(sort, tr("sort", "move_up"))
    assert sort.ordered_files() == order
    _click(sort, tr("sort", "move_down"))
    assert sort.ordered_files() == ["b.py", "a.py", "c.py"]
    _click(sort, tr("sort", "reset_default"))
    assert sort.ordered_files() == order


def test_delete_requires_confirmation_in_plugin_language(widget, tr):
    """取消后自定义规则仍在，明确确认才删除，恢复内置按钮始终禁用。"""
    store = RuleStore(PLUGIN_DIR)
    store.save_user_rule(CUSTOM)
    dialog = LanguageDialog(tr, store, widget)
    dialog._list.setCurrentRow(dialog._list.count() - 1)
    assert not dialog._restore_button.isEnabled()
    for delete in (False, True):
        dialog._delete_button.click()
        confirmation = _visible_dialog(dialog)
        assert confirmation.ok_button().text() == tr("language", "delete")
        assert confirmation.cancel_button().text() == tr("dialog", "cancel")
        button = confirmation.ok_button() if delete else confirmation.cancel_button()
        button.click()
        assert store.is_overridden("Sample") is not delete
    assert not dialog._save_button.isEnabled()
    assert dialog._name_edit.text() == ""


def test_rule_validation_uses_plugin_language(widget, tr):
    """空表单和未配对的块注释均显示当前语言的可操作提示。"""
    dialog = LanguageDialog(tr, RuleStore(PLUGIN_DIR), widget)
    dialog._on_add()
    with patch.object(Message, "warning") as warning:
        dialog._save_button.click()
        expected = [tr("language", key) for key in (
            "name_required", "extensions_required", "comments_required")]
        warning.assert_called_once_with(dialog, "\n".join(expected))
        dialog._block_edit.setText("/*")
        dialog._save_button.click()
        warning.assert_called_with(dialog, tr("language", "pair_error"))


def test_notification_buttons_follow_plugin_language(widget, tr):
    """成功、失败、空目录和后台拒绝等所有非阻塞通知均只显示一个本地化按钮。"""
    operations = [
        lambda: widget._after_scan(ScanResult("empty")),
        lambda: widget._report_scan_error("unavailable"),
        lambda: widget._report_export_failure("unavailable"),
        lambda: widget._report_export_success({"file_count": 1, "output_path": "test.docx"}),
        lambda: widget._submission_failed("pure-code-scan"),
    ]
    for operation in operations:
        operation()
        info = _visible_dialog(widget)
        assert info.ok_button().text() == tr("dialog", "acknowledge")
        assert info.cancel_button().isHidden()
        info.ok_button().click()


def _translation_keys(language):
    """读取语言包的全部键与格式占位符，同时检查重复键和空文案。"""
    root = ET.parse(PLUGIN_DIR / "text" / f"{language}.xml").getroot()
    assert root.get("language") == language
    keys = {}
    for group in root.findall("group"):
        for entry in group.findall("text"):
            key = group.get("name"), entry.get("key")
            assert key not in keys and entry.text and entry.text.strip()
            keys[key] = {field for _, field, _, _ in Formatter().parse(entry.text) if field}
    return keys


def test_catalogs_cover_literal_plugin_calls():
    """覆盖 tr 和 self._tr 的字面量调用，两个语言包必须具有相同的键和参数。"""
    zh = _translation_keys("zh")
    assert _translation_keys("en") == zh
    for source in (PLUGIN_DIR / "ui").glob("*.py"):
        tree = ast.parse(source.read_text(encoding="utf-8"))
        for call in (node for node in ast.walk(tree) if isinstance(node, ast.Call)):
            name = getattr(call.func, "attr", None) or getattr(call.func, "id", None)
            if name not in {"tr", "_tr"} or len(call.args) < 2:
                continue
            if not all(isinstance(arg, ast.Constant) for arg in call.args[:2]):
                continue
            key = tuple(arg.value for arg in call.args[:2])
            assert key in zh, (source, call.lineno, key)
            assert zh[key] == {option.arg for option in call.keywords}, (source, call.lineno)
