"""验证未受理任务不会卡住工具栏、重复执行或清空原有项目。"""

from unittest.mock import Mock

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog

from core.interfaces import TaskStatus

from pure_code.function.project_scanner import ScanResult
from pure_code.ui.main_widget import Dialog, FileTypeDialog, _UiState


@pytest.fixture
def notice(monkeypatch):
    """捕获消息，避免弹窗阻塞测试。"""
    show = Mock()
    monkeypatch.setattr(Dialog, "info", show)
    return show


@pytest.fixture
def ready(widget):
    """准备三个文件、一次取消勾选和一份反向排序。"""
    widget._project_root = "original"
    widget._tree_panel.load_files(["a.py", "b.py", "c.py"])
    tree = widget._tree_panel._tree
    tree.topLevelItem(1).setCheckState(0, Qt.CheckState.Unchecked)
    widget._custom_order = ["c.py", "a.py"]
    widget._set_state(_UiState.READY)
    return widget


def _assert_preserved(view):
    """确认上一个项目的选择和顺序仍可直接使用。"""
    assert view._state == _UiState.READY
    assert view._project_root == "original"
    assert view._tree_panel.checked_files() == ["a.py", "c.py"]
    assert view._ordered_checked_files() == ["c.py", "a.py"]
    assert all(action.isEnabled() for action in view._actions.values())


@pytest.mark.parametrize("error", [None, RuntimeError("queue closed")])
def test_first_scan_recovers_and_can_retry(widget, notice, error):
    """首次提交未受理或异常时允许重新选目录，后续受理不提前结束。"""
    submit = widget._services.task_manager.register_async_task
    submit.side_effect = [error, "retry-id"]
    widget._start_scan("new")
    assert widget._state == _UiState.IDLE
    assert widget._actions["select_dir"].isEnabled()
    assert not widget._actions["start_export"].isEnabled()
    assert not widget._actions["sort_files"].isEnabled()
    widget._service.scan_project.assert_not_called()
    widget._services.logger.error.assert_called_once()
    notice.assert_called_once()
    assert "重试" in notice.call_args.args[2]
    if error:
        assert str(error) in notice.call_args.args[2]
    widget._start_scan("new")
    assert submit.call_count == 2
    assert widget._state == _UiState.SCANNING
    assert not widget._actions["select_dir"].isEnabled()


@pytest.mark.parametrize("error", [None, RuntimeError("storage busy")])
@pytest.mark.parametrize("exporting", [False, True])
def test_rejected_operation_preserves_selection(ready, notice, error, exporting):
    """重复扫描与导出提交失败均保留项目，且没有同步补跑。"""
    submit = ready._services.task_manager.register_async_task
    submit.side_effect = [error]
    if exporting:
        ready._begin_export(ready._ordered_checked_files(), "target.docx")
        assert ready._settings_panel._progress_bar.status() == "error"
    else:
        ready._start_scan("new")
    _assert_preserved(ready)
    submit.assert_called_once()
    ready._service.run_export.assert_not_called()
    ready._service.scan_project.assert_not_called()
    ready._services.logger.error.assert_called_once()
    notice.assert_called_once()
    assert notice.call_args.args[2] in ready._settings_panel._log_view.toPlainText()
    assert "重试" in notice.call_args.args[2]


@pytest.mark.parametrize("outcome", ["failed", "empty", "cancel"])
def test_scan_ends_without_replacing_project(ready, notice, monkeypatch, outcome):
    """回调失败、目录为空或用户取消时继续使用原来的文件树。"""
    monkeypatch.setattr(FileTypeDialog, "exec", lambda self: QDialog.DialogCode.Rejected)
    ready._start_scan("new")
    if outcome == "failed":
        ready._handle_scan_result(TaskStatus.FAILED, None, "denied")
        ready._services.logger.error.assert_called_once()
    else:
        files = ["x.py"] if outcome == "cancel" else []
        ready._handle_scan_result(TaskStatus.COMPLETED, ScanResult("new", files), None)
    _assert_preserved(ready)
    assert notice.call_count == int(outcome != "cancel")


def test_export_retry_goes_through_callback(ready, notice):
    """重试后清除错误进度，正常受理的导出只在完成回调后解锁。"""
    submit = ready._services.task_manager.register_async_task
    submit.side_effect = [None, "accepted"]
    for _ in range(2):
        ready._begin_export(ready._ordered_checked_files(), "target.docx")
    progress = ready._settings_panel._progress_bar
    assert progress.status() == "normal"
    assert ready._state == _UiState.EXPORTING
    assert not ready._actions["start_export"].isEnabled()
    args = submit.call_args.kwargs["args"]
    assert args[:3] == ("original", ["c.py", "a.py"], "target.docx")
    result = {"output_path": "target.docx", "file_count": 2}
    submit.call_args.kwargs["callback"]("accepted", TaskStatus.COMPLETED, result, None)
    _assert_preserved(ready)
    assert progress.status() == "success"
    assert notice.call_count == 2


@pytest.mark.parametrize("fails", [False, True])
def test_missing_task_manager_runs_once(widget, fails):
    """只有管理器未注入时才同步降级，业务异常也只通知一次。"""
    widget._services.task_manager = None
    value = RuntimeError("failed") if fails else "result"
    operation = Mock(side_effect=[value])
    callback = Mock()
    widget._submit_task("operation", operation, callback, ("input",))
    operation.assert_called_once_with("input")
    widget._services.logger.warning.assert_called_once()
    if fails:
        callback.assert_called_once_with(None, TaskStatus.FAILED, None, value)
    else:
        callback.assert_called_once_with(None, TaskStatus.COMPLETED, value, None)


def test_sync_callback_error_is_not_reported_twice(widget):
    """同步回调自身的错误不能当成业务错误再回调一次。"""
    callback = Mock(side_effect=ValueError("callback error"))
    with pytest.raises(ValueError, match="callback error"):
        widget._run_sync(Mock(return_value=1), callback, ())
    callback.assert_called_once_with(None, TaskStatus.COMPLETED, 1, None)
