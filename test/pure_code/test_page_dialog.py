"""用真实 Qt PDF 设备验证跳页、选择、后台失败和清单衔接。"""

from io import BytesIO
from unittest.mock import Mock, patch

import pytest
from pypdf import PdfReader, PdfWriter
from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtPdfWidgets import QPdfView
from PySide6.QtWidgets import QDialog, QFileDialog

from core.interfaces import TaskStatus

from pure_code.function.page_selection import INVALID_PDF, PagePreview, PageRange
from pure_code.function.word_preview import WORD_UNAVAILABLE
from pure_code.service import PureCodeService
from pure_code.ui.main_widget import Dialog, Message, TASK_NAME_PREVIEW, _UiState
from pure_code.ui.page_dialog import PageDialog


@pytest.fixture
def proof():
    """创建 7 张不同宽度的 PDF 页面。"""
    stream = BytesIO()
    with PdfWriter() as writer:
        for number in range(1, 8):
            writer.add_blank_page(width=500 + number, height=700)
        writer.write(stream)
    return PagePreview.verified(stream.getvalue(), 7)


@pytest.fixture(params=["zh", "en"])
def dialog(proof, widget, request, translator):
    """测试中执行和生产界面一样的关闭顺序。"""
    view = PageDialog(translator(request.param), proof, widget)
    view.show()
    QCoreApplication.processEvents()
    yield view
    view.reject()
    view.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    assert not widget.findChildren(PageDialog)


def test_view_navigate_zoom(dialog):
    """最后一页、第一页和适应宽度后切页都保持正确页号。"""
    assert not dialog.previous.isEnabled() and not dialog.first.isEnabled()
    dialog.next.click()
    assert dialog.page.value() == 2 and dialog.view.pageNavigator().currentPage() == 1
    dialog.fit.set_current(1)
    dialog.page.setValue(7)
    assert not dialog.next.isEnabled() and dialog.view.pageNavigator().currentPage() == 6
    assert dialog.view.zoomMode() == QPdfView.ZoomMode.FitToWidth
    dialog.previous.click()
    assert dialog.page.value() == 6
    dialog.fit.set_current(0)
    assert dialog.view.zoomMode() == QPdfView.ZoomMode.FitInView


def test_included_indicator_and_empty(dialog):
    """全部、重叠与空范围下按钮和当前页状态一致。"""
    dialog.mode.set_current(1)
    assert dialog.first.isEnabled() and len(dialog.selection().indices(7)) == 7
    dialog.first.setValue(0)
    dialog.last.setValue(1)
    assert dialog._tr("page", "omitted") in dialog.current.text()
    dialog.page.setValue(7)
    assert dialog._tr("page", "included") in dialog.current.text()
    dialog.last.setValue(0)
    assert not dialog.ok_button().isEnabled()
    dialog.mode.set_current(0)
    assert dialog.ok_button().isEnabled() and dialog.selection() == PageRange(7, 0)


@pytest.fixture
def workspace(widget, tmp_path, monkeypatch, proof):
    """使用实际清单、页面提取及写入，只隔离 Office 和对话框。"""
    monkeypatch.setattr("pure_code.service.LoggerManager", Mock)
    widget._services.task_manager = None
    widget._service = PureCodeService()
    widget._service.preview_document = Mock(return_value=proof)
    (tmp_path / "app.py").write_bytes(b"answer = 42 # comment")
    widget._load_project(widget._service.scan_project(tmp_path), {".py"})
    widget._memory.output = str(tmp_path / "keep.docx")
    with patch.object(Dialog, "info"), patch.object(Message, "info"), patch.object(Message, "warning"):
        yield widget


def test_check_then_preview_and_save(workspace, tmp_path):
    """一次点击从检查衔接预览和保存，既有 Word 输出路径不被 PDF 替换。"""
    output = tmp_path / "printed.pdf"
    with patch.object(PageDialog, "exec", return_value=QDialog.DialogCode.Accepted), \
            patch.object(PageDialog, "selection", return_value=PageRange(1, 1)), \
            patch.object(QFileDialog, "getSaveFileName", return_value=(str(output), "")):
        workspace._settings_panel.preview.click()
    workspace._service.preview_document.assert_called_once()
    assert workspace._service.preview_document.call_args.args[3] == workspace._review.report.revision
    assert workspace._memory.output.endswith("keep.docx")
    assert workspace._state == _UiState.READY and not workspace._settings_panel._spinner.is_spinning()
    assert not workspace._delivery.result.isHidden()
    with PdfReader(output) as result:
        assert [page.mediabox.width for page in result.pages] == [501, 507]


def test_review_pauses_before_opening_word(workspace, tmp_path):
    """包含敏感候选时先交给用户核对，第二次点击可关闭预览。"""
    (tmp_path / ".env").write_bytes(b"sample=42")
    workspace._load_project(workspace._service.scan_project(tmp_path), {".py", ""})
    with patch.object(PageDialog, "exec", return_value=QDialog.DialogCode.Rejected), \
            patch.object(QFileDialog, "getSaveFileName") as save:
        workspace._settings_panel.preview.click()
        workspace._service.preview_document.assert_not_called()
        workspace._settings_panel.preview.click()
        workspace._service.preview_document.assert_called_once()
    save.assert_not_called()
    assert workspace._state == _UiState.READY and workspace._delivery.result.isHidden()


@pytest.mark.parametrize("error", [WORD_UNAVAILABLE, INVALID_PDF])
def test_preview_failure_still_allows_docx(workspace, tmp_path, error):
    """预览不可用时给出本地化建议，保留原有的 DOCX 导出能力。"""
    workspace._service.preview_document.side_effect = OSError(error)
    workspace._settings_panel.preview.click()
    assert Dialog.info.call_args.args[2] == workspace._export_recovery_message(error)
    assert not workspace._settings_panel._spinner.is_spinning()
    assert workspace._state == _UiState.READY
    with patch.object(workspace, "_ask_output_path", return_value=str(tmp_path / "normal.docx")):
        workspace._header.export.click()
    assert (tmp_path / "normal.docx").is_file()


@pytest.mark.parametrize("status", [TaskStatus.CANCELLED, TaskStatus.FAILED])
def test_preview_submission_or_cancel(workspace, status):
    """取消和队列拒绝不留下加载动画，也不会禁用再次尝试。"""
    workspace._start_review()
    with patch.object(workspace, "_submit_task"):
        workspace._preview_pages()
    panel = workspace._settings_panel
    assert panel._spinner.is_spinning() and not panel.preview.isEnabled()
    if status == TaskStatus.CANCELLED:
        workspace._handle_export_result(status, None, None)
    else:
        workspace._submission_failed(TASK_NAME_PREVIEW)
    assert workspace._state == _UiState.READY and panel.preview.isEnabled()
    assert not panel._spinner.is_spinning()
