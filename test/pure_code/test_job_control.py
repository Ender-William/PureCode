"""协作取消、回调节流与取消后目标保护。"""

from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest
from docx import Document

from core.interfaces import TaskStatus
from core.task.cancellation import CancellationToken, TaskCancelled

from pure_code.function import atomic_output
from pure_code.function.document_exporter import DocxExporter
from pure_code.function.operation import checkpoint, perform
from pure_code.function.project_scanner import ProjectScanner
from pure_code.service import PureCodeService
from pure_code.ui.jobs import Job, ProgressBatch, percentage
from pure_code.ui.main_widget import Message, _UiState


@pytest.mark.parametrize("stage", ["inspect", "line", "package"])
@pytest.mark.parametrize("exists", [True, False])
def test_cancel_before_commit(tmp_path, monkeypatch, stage, exists):
    """检查、写入及包校验时取消均不改变目标，不留暂存。"""
    monkeypatch.setattr("pure_code.service.LoggerManager", Mock)
    path = tmp_path / "out.docx"
    if exists:
        path.write_bytes(b"keep me")
    source = tmp_path / "main.py"
    source.write_bytes(b"x=1\ny=2\n")
    token = CancellationToken()
    progress = _cancel_at(token, stage, monkeypatch)
    with pytest.raises(TaskCancelled):
        perform(token, tmp_path, [source.name], path, True, progress, operation=PureCodeService().run_export)
    assert path.exists() == exists
    if exists:
        assert path.read_bytes() == b"keep me"
    assert not list(tmp_path.glob(".pure-code-*"))
    checkpoint()


def _cancel_at(token, stage, monkeypatch):
    """在目标阶段实际执行底层操作后才请求取消。"""
    if stage == "inspect":
        return lambda *args: token.cancel()
    owner, name = (DocxExporter, "_append_code_line") if stage == "line" else (atomic_output, "_verify_package")
    original = getattr(owner, name)

    def wrapped(*args):
        original(*args)
        token.cancel()

    monkeypatch.setattr(owner, name, wrapped)
    return None


def test_late_cancel_returns_real_document(tmp_path, monkeypatch):
    """已完成原子提交后到达的取消不能取代真实结果。"""
    monkeypatch.setattr("pure_code.service.LoggerManager", Mock)
    path = tmp_path / "out.docx"
    (tmp_path / "a.py").write_bytes(b"answer=42")
    token = CancellationToken()
    original = atomic_output._replace

    def publish(*args):
        original(*args)
        token.cancel()

    monkeypatch.setattr(atomic_output, "_replace", publish)
    result = perform(token, tmp_path, ["a.py"], path, operation=PureCodeService().run_export)
    assert result["file_count"] == 1
    assert "answer=42" in [p.text for p in Document(path).paragraphs]


def test_cancel_while_scanning(tmp_path):
    """队列中取消及目录遍历中取消均停止。"""
    token = CancellationToken()
    (tmp_path / "a.py").touch()
    with patch("pure_code.function.project_scanner.checkpoint", side_effect=TaskCancelled()):
        with pytest.raises(TaskCancelled):
            perform(token, tmp_path, operation=ProjectScanner().scan)
    token.cancel()
    with pytest.raises(TaskCancelled):
        perform(token, tmp_path, operation=ProjectScanner().scan)


def test_register_cancellable_or_fallback():
    """原生队列接收令牌，普通队列独立令牌也能中断。"""
    native = SimpleNamespace(register_cancellable_task=Mock(return_value="task"),
                             request_task_cancellation=Mock())
    job = Job(native, "plugin")
    assert job.submit("check", str, Mock(), (42,)) == "task"
    registered = native.register_cancellable_task.call_args.args[-1]
    assert registered(CancellationToken(), 42) == "42"
    job.cancel()
    native.request_task_cancellation.assert_called_once_with("task")
    fallback = SimpleNamespace(register_async_task=Mock(return_value="fallback"))
    job = Job(fallback, "plugin")
    job.submit("check", str, Mock(), (42,))
    job.cancel()
    with pytest.raises(TaskCancelled):
        fallback.register_async_task.call_args.args[-1](42)


def test_ui_cancel_waits_for_callback(widget):
    """取消请求未收到工作线程回调前不解锁，完成后可继续选项目。"""
    widget._start_scan("new")
    widget._header.cancel.click()
    assert widget._state == _UiState.CANCELLING
    assert not widget._actions["select_dir"].isEnabled()
    with patch.object(Message, "info") as notify:
        widget._handle_scan_result(TaskStatus.CANCELLED, None, None)
    notify.assert_called_once()
    assert widget._state == _UiState.IDLE
    assert widget._actions["select_dir"].isEnabled() and widget._header.cancel.isHidden()


def test_progress_never_rewinds_or_finishes_before_save():
    """保留首末处理通知和写入边界，减少 Qt 排队事件。"""
    events = []
    callback = ProgressBatch(lambda *args: events.append(args))
    for index in range(8000):
        callback(f"{index}.py", index, 8000)
    callback("", 8000, 8000)
    for index in range(501):
        callback("", index, 500)
    assert events[0][0] == "0.py" and ("7999.py", 7999, 8000) in events
    assert len(events) < 210 and events[-1] == ("", 500, 500)
    values = [percentage(path, done, total, not path and total == 500, False)
              for path, done, total in events]
    assert values == sorted(values) and max(values) == 99
