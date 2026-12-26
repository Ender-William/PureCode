"""Word 模板与导出结果在真实 Qt 控件中的回归。"""

from unittest.mock import Mock, patch

import pytest
from docx import Document
from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QDialog, QScrollArea

from pure_code.function.document_options import DocumentOptions, compact_template
from pure_code.function.layout_estimate import LineMetrics
from pure_code.service import PureCodeService
from pure_code.ui.document_dialog import DocumentDialog, Message
from pure_code.ui.main_widget import Dialog, _UiState


@pytest.fixture(params=["zh", "en"])
def template(qt_app, translator, request):
    """以长行、短行和空行覆盖中英文折行提示。"""
    metrics = LineMetrics()
    metrics.add("demo.py", "\n" + "m" * 100 + "\nx")
    dialog = DocumentDialog(translator(request.param), "Demo", DocumentOptions(), metrics)
    yield dialog
    dialog.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def test_live_estimate_and_reset(template):
    """预设保留软件信息并更新折行示例，缩小时表单可滚动。"""
    template._edits["software"].setText("Editor")
    template._edits["version"].setText("v1")
    template._populate(compact_template(), preset=True)
    assert template.options().title("Demo") == "Editor v1"
    assert template.options().page_numbers
    assert "demo.py" in template._sample.toolTip() and not template._sample.isHidden()
    template._numbers["font_size"].setValue(6)
    assert template._sample.isHidden() and "2" in template._counts.text()
    template.resize(700, 420)
    template.show()
    QCoreApplication.processEvents()
    assert template.findChild(QScrollArea).verticalScrollBar().maximum() > 0


def test_rejects_bad_font_with_recovery(template):
    """版式无效时不沿用旧估算，修复后能确认。"""
    template._edits["font"].clear()
    with patch.object(Message, "warning") as warning:
        template.accept()
    warning.assert_called_once()
    assert template.result() != QDialog.DialogCode.Accepted and template._counts.isHidden()
    template._edits["font"].setText("Consolas")
    template.accept()
    assert template.result() == QDialog.DialogCode.Accepted and not template._counts.isHidden()


def test_edit_cancel_or_save_and_export(widget, tmp_path, monkeypatch):
    """变更版式沿用内容清单，真正输出后才显示两个快捷操作。"""
    monkeypatch.setattr("pure_code.service.LoggerManager", Mock)
    widget._services.task_manager = None
    widget._service = PureCodeService()
    (tmp_path / "demo.py").write_bytes(b"q = 42")
    widget._load_project(widget._service.scan_project(tmp_path), {".py"})
    _edit_template(widget)
    widget._start_review()
    report = widget._review.report
    assert widget._delivery.result.isHidden()
    target = tmp_path / "out.docx"
    with patch.object(Dialog, "info"):
        widget._begin_export(["demo.py"], str(target))
    assert widget._state is _UiState.READY and widget._review.report is report
    assert [item.text for item in Document(target).paragraphs] == ["demo.py", "q = 42"]
    assert not widget._delivery.result.isHidden()
    assert widget._snapshot().document == widget._memory.document


def _edit_template(widget):
    with patch.object(DocumentDialog, "exec", return_value=QDialog.DialogCode.Rejected):
        widget._settings_panel.template.click()
    assert widget._memory.document == {}
    with patch.object(DocumentDialog, "exec", return_value=QDialog.DialogCode.Accepted), \
            patch.object(DocumentDialog, "options", return_value=compact_template()), patch.object(Message, "success"):
        widget._settings_panel.template.click()
    assert widget._delivery.current() == compact_template()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    assert not widget.findChildren(DocumentDialog)


def test_invalid_stored_template_recovers(widget):
    """损坏的保存配置仅提示一次。"""
    widget._memory.document = {"font_size": "broken"}
    with patch.object(Message, "warning") as warning:
        assert widget._delivery.current() == widget._delivery.current() == DocumentOptions()
    warning.assert_called_once()
    widget._logger.warning.assert_called_once()


def test_open_result_requires_user_action(widget, tmp_path):
    """点击才打开，文件丢失或系统拒绝时记录错误并提示。"""
    path = tmp_path / "演示 文档.docx"
    path.touch()
    bar = widget._delivery.result
    with patch.object(QDesktopServices, "openUrl", return_value=True) as launch, patch.object(Message, "error") as msg:
        bar.saved(str(path))
        launch.assert_not_called()
        bar.document.click()
        assert launch.call_args.args[0].toLocalFile() == path.as_posix()
        path.unlink()
        bar.document.click()
        launch.return_value = False
        bar.directory.click()
        assert launch.call_count == 2 and msg.call_count == 2
        assert launch.call_args.args[0].toLocalFile() == tmp_path.as_posix()
    assert widget._logger.error.call_count == 2
    bar.saved(str(tmp_path / "other.bat"))
    assert not bar.document.isEnabled()
