"""工作区从导出按钮进入检查并确认后生成 DOCX 的原生 Qt 回归。"""

from unittest.mock import Mock, patch

import pytest
from docx import Document
from PySide6.QtCore import QCoreApplication, QEvent, Qt
from PySide6.QtWidgets import QDialog

from core.interfaces import TaskStatus

from pure_code.function.manifest import Action, Choice
from pure_code.service import PureCodeService
from pure_code.ui.main_widget import Dialog, FileTypeDialog, Message, _UiState


@pytest.fixture
def workspace(widget, tmp_path, monkeypatch):
    """用同步降级路径跑通真实业务，仅替代宿主和文件选择。"""
    monkeypatch.setattr("pure_code.service.LoggerManager", Mock)
    widget._service = PureCodeService()
    widget._services.task_manager = None
    root = tmp_path / "demo"
    root.mkdir()
    (root / "app.py").write_bytes(b"answer = 42 # source")
    (root / ".env").write_bytes(b"private=yes")
    scan = widget._service.scan_project(root)
    widget._load_project(scan, set(scan.extension_counts))
    widget._ask_output_path = Mock(return_value=str(tmp_path / "generated.docx"))
    with patch.object(Dialog, "info"), patch.object(Message, "info"), patch.object(Message, "warning"):
        yield widget


def test_start_pauses_on_flags_and_confirms(workspace):
    """风险先显示，显式确认后才生成文档。"""
    view = workspace
    view._header.export.click()
    view._ask_output_path.assert_not_called()
    assert view._state is _UiState.READY
    assert view._review.report.summary()["included"] == 1
    view._review._change(".env", Choice(Action.INCLUDE))
    assert view._review.report.summary()["included"] == 2
    view._header.export.click()
    view._ask_output_path.assert_called_once()
    texts = [p.text for p in Document(view._ask_output_path.return_value).paragraphs]
    assert texts == ["demo", ".env", "private=yes", "app.py", "answer = 42"]


def test_clean_project_flows_to_save_and_invalidates(workspace):
    """只选源码时继续导出，切换开关或勾选后旧确认失效。"""
    view = workspace
    env = view._tree_panel._tree.topLevelItem(0)
    env.setCheckState(0, Qt.CheckState.Unchecked)
    QCoreApplication.processEvents()
    view._header.export.click()
    view._ask_output_path.assert_called_once()
    assert view._review.report.summary()["flagged"] == 0
    view._settings_panel._blank_switch.click()
    assert view._review.report is None
    view._settings_panel.review.check.click()
    assert view._review.report is not None
    env.setCheckState(0, Qt.CheckState.Checked)
    QCoreApplication.processEvents()
    assert view._review.report is None


def test_zero_and_error_do_not_show_save(workspace):
    """无可导出结果和检查阶段异常均可恢复，拒绝使用陈旧清单。"""
    view = workspace
    view._review.choices["app.py"] = Choice(Action.EXCLUDE)
    view._header.export.click()
    view._header.export.click()
    view._ask_output_path.assert_not_called()
    view._show_review(False, TaskStatus.FAILED, None, "error")
    assert view._review.report is None and view._state is _UiState.READY
    assert view._actions["select_dir"].isEnabled()


def test_cancel_releases_type_dialog(workspace):
    """多次打开并取消都释放弹窗，保留原项目。"""
    view = workspace
    with patch.object(FileTypeDialog, "exec", return_value=QDialog.DialogCode.Rejected):
        for _ in range(3):
            view._refilter_project()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    assert view.findChildren(FileTypeDialog) == []
    assert view._tree_panel.checked_files() == [".env", "app.py"]
