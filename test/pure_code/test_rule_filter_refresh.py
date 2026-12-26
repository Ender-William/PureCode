"""规则编辑、文件类型预设与已检查清单联动。"""

from unittest.mock import Mock, patch

import pytest
from PySide6.QtWidgets import QDialog

from pure_code.function.rule_store import RuleStorageError
from pure_code.service import PureCodeService
from pure_code.ui.main_widget import FileTypeDialog, LanguageDialog, Message

RULE = {"name": "Local", "extensions": [".ixlang"], "line_comments": ["##"]}
REJECTED = QDialog.DialogCode.Rejected


@pytest.fixture
def workspace(widget, tmp_path, monkeypatch):
    """仅先勾选 Python，保持新语言文件仍在扫描索引内。"""
    monkeypatch.setattr("pure_code.service.LoggerManager", Mock)
    (tmp_path / "a.py").write_text("number = 0", encoding="utf-8")
    (tmp_path / "b.ixlang").write_text("answer = 42 ## demo", encoding="utf-8")
    widget._service = PureCodeService()
    widget._services.task_manager = None
    scan = widget._service.scan_project(tmp_path)
    widget._load_project(scan, scan.recognized)
    widget._start_review()
    assert widget._review.report is not None
    return widget


def test_preset_uses_latest_rules_without_rescanning(workspace):
    """保存、删除后分别重取生效扩展名。取消重新筛选不顺带修改当前选择。"""
    picked = []

    def choose(dialog):
        dialog._source_button.click()
        picked.append(dialog.selected_extensions())
        return REJECTED

    store = workspace._service.get_rule_store()
    with patch.object(FileTypeDialog, "exec", choose), patch.object(workspace._service, "scan_project") as scan:
        assert store.save_edit(RULE) == []
        workspace._refilter_project()
        assert store.delete_language(RULE["name"])
        workspace._refilter_project()
        scan.assert_not_called()
    assert picked == [{".py", ".ixlang"}, {".py"}]
    assert workspace._tree_panel.checked_files() == ["a.py"]


@pytest.mark.parametrize("invalid", [False, True])
def test_cancel_or_invalid_edit_preserves_report(workspace, invalid):
    """查看后关闭、校验未通过均不让已检查的内容失效。"""
    report = workspace._review.report

    def edit(dialog):
        if invalid:
            dialog._new_rule()
            assert not dialog._save_form()
        return REJECTED

    with patch.object(LanguageDialog, "exec", edit), patch.object(Message, "warning"):
        workspace._open_language_dialog()
    assert workspace._review.report is report


def test_successful_edit_invalidates_even_if_dialog_then_cancelled(workspace):
    """保存立即生效，关闭窗口时点取消也不可继续使用旧结果。"""
    def edit(dialog):
        dialog._new_rule()
        assert dialog._save_rule(RULE)
        return REJECTED

    with patch.object(LanguageDialog, "exec", edit), patch.object(Message, "warning"):
        workspace._open_language_dialog()
    assert workspace._review.report is None
    assert workspace._service.get_rule_store().rule_for_extension("ixlang")["name"] == "Local"


def test_restore_and_delete_send_one_notification_each(workspace):
    """仅成功改变规则的操作产生信号，取消删除无副作用。"""
    store = workspace._service.get_rule_store()
    assert store.save_edit(RULE) == []
    assert store.save_user_rule({"name": "Python", "extensions": [".py"], "line_comments": ["##"]}) == []
    dialog = LanguageDialog(workspace._tr, store, workspace)
    notify = Mock()
    dialog.rules_changed.connect(notify)
    with patch.object(Message, "success"):
        dialog._delete_rule("Local", False)
        notify.assert_not_called()
        dialog._delete_rule("Local", True)
        dialog._restore_rule("Python")
    assert notify.call_count == 2


def test_refilter_read_error_preserves_selection(workspace):
    """存储异常时保留上次类型集合，不给出不完整的已识别预设。"""
    store = workspace._service.get_rule_store()
    with patch.object(store, "snapshot", side_effect=RuleStorageError("offline")), \
            patch.object(FileTypeDialog, "exec") as popup, patch.object(Message, "error") as error:
        workspace._refilter_project()
    popup.assert_not_called()
    error.assert_called_once_with(workspace, workspace._tr("language", "storage_error"))
    assert workspace._scan.recognized == {".py"}
    assert workspace._tree_panel.checked_files() == ["a.py"]
