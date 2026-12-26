"""项目、后台进度与导出反馈在语言和任务切换后的有效性。"""

from html import escape
from pathlib import Path
from unittest.mock import patch

import pytest

from core.interfaces import TaskStatus

from pure_code.function.manifest import Choice, Entry, Manifest
from pure_code.function.source_reader import Source
from pure_code.ui.main_widget import Dialog, _UiState


def _english(widget, translator):
    widget._i18n.tr = translator("en")
    widget._retranslate_ui()


def test_review_status_translates_without_rewriting_logs(widget, translator):
    """仅更换当前摘要的语言，检查失效后不显示旧统计。"""
    row = Entry("mod.py", "Python", Source("x", "utf-8"), "x", (), True, Choice())
    widget._review.show(Manifest((row,), "rules"), False)
    panel = widget._settings_panel
    history = panel._log_view.toPlainText()
    assert widget._tr("review", "complete", count=1, skipped=0) in history
    _english(widget, translator)
    assert panel._progress_label.toolTip() == widget._tr("review", "complete", count=1, skipped=0)
    assert panel._log_view.toPlainText() == history
    widget._review.invalidate()
    widget._retranslate_ui()
    assert not panel._progress_label.toolTip()


@pytest.mark.parametrize("waiting", ["loading", "saving"])
def test_waiting_and_clear(widget, translator, waiting):
    """不定进度也能重译，清理日志后不可复活。"""
    panel = widget._settings_panel
    panel.waiting(waiting)
    _english(widget, translator)
    assert panel._progress_label.toolTip() == widget._tr("page", waiting)
    assert not panel._spinner.isHidden()
    panel.clear_log()
    widget._retranslate_ui()
    assert not panel._progress_label.toolTip() and not panel._log_view.toPlainText()
    assert panel._spinner.isHidden()


def test_progress_path_is_plain_and_full(widget, translator):
    """真实的文件名不会被当成富文本，重译保留计数。"""
    panel = widget._settings_panel
    widget._set_state(_UiState.CHECKING)
    name = "docs/feature & tests/source.py"
    widget._handle_export_progress(name, 1, 7)
    _english(widget, translator)
    label = widget._tr("task", "progress_item", done=2, total=7, file=name)
    assert panel._progress_label.toolTip() == escape(label)
    assert name in panel._log_view.toPlainText()


@pytest.mark.parametrize("suffix,group,details,params", [
    ("docx", "task", {"file_count": 5}, {"count": 5}),
    ("pdf", "page", {"pages": 11, "total": 30}, {"pages": 11}),
])
def test_result_separates_summary_from_path(widget, translator, tmp_path, suffix, group, details, params):
    """任务摘要、完整路径和快捷操作分别展示，切换语言时不重复追加。"""
    path = tmp_path / "Long & Short" / f"结果.{suffix}"
    with patch.object(Dialog, "info"):
        widget._handle_export_result(TaskStatus.COMPLETED, {"output_path": str(path), **details}, None)
    bar = widget._delivery.result
    assert bar.name._full_text == path.name and bar.name.toolTip() == escape(str(path))
    assert bar.name.accessibleName() == str(path)
    _english(widget, translator)
    panel = widget._settings_panel
    assert panel._progress_label.toolTip() == widget._tr(group, "ready", **params)
    assert panel._log_view.toPlainText().count(str(path)) == 1


def test_submission_failure_does_not_offer_previous_output(widget, translator):
    """新提交被拒绝，状态栏不会保留上一份成果。"""
    widget._project_root = str(Path("demo"))
    widget._tree_panel.load_files(["demo.py"])
    widget._delivery.result.saved("previous.docx")
    widget._services.task_manager.register_async_task.return_value = None
    with patch.object(Dialog, "info"):
        widget._begin_export(["demo.py"], "next.docx")
    _english(widget, translator)
    assert widget._settings_panel._progress_label.toolTip() == widget._tr("task", "not_started")
    assert widget._delivery.result.isHidden()


def test_cancelled_scan_clears_scanning_caption(widget, translator):
    """新目录未确认，恢复之前的项目后清除扫描中的文字。"""
    widget._project_root = "old"
    widget._start_scan("new")
    assert widget._settings_panel._progress_label.toolTip() == widget._tr("task", "scanning")
    widget._restore_project_state()
    _english(widget, translator)
    assert widget._state == _UiState.READY
    assert not widget._settings_panel._progress_label.toolTip()
