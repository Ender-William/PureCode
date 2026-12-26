"""分页窗口反复关闭和快速翻页时检查 Qt 对象有效性。"""

from io import BytesIO

import pytest
from pypdf import PdfWriter
from PySide6.QtCore import QCoreApplication, QEvent, Qt, qInstallMessageHandler
from PySide6.QtPdf import QPdfDocument
from shiboken6 import isValid

from pure_code.function.page_selection import PagePreview
from pure_code.ui.page_dialog import PageDialog


def _pages():
    stream = BytesIO()
    with PdfWriter() as writer:
        for width in (500, 520):
            writer.add_blank_page(width=width, height=650)
        writer.write(stream)
    return PagePreview.verified(stream.getvalue(), 2)


@pytest.mark.parametrize("action", ["accept", "reject", "close"])
def test_closes_without_null_pdf_links(widget, qt_app, action):
    """关闭设备后视图和文档一起释放，不要求内部链接模型引用空文档。"""
    diagnostics = []
    previous = qInstallMessageHandler(lambda kind, context, text: diagnostics.append(text))
    try:
        dialog = PageDialog(widget._tr, _pages(), widget)
        dialog.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        dialog.show()
        qt_app.processEvents()
        dialog.page.setValue(2)
        getattr(dialog, action)()
        assert not dialog._buffer.isOpen() and dialog._doc.status() == QPdfDocument.Status.Null
        dialog.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        assert not isValid(dialog._doc) and not isValid(dialog.view)
    finally:
        qInstallMessageHandler(previous)
    assert not [line for line in diagnostics if "QPdf" in line or "nullptr" in line]
