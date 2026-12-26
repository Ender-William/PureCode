"""显示 Word 输出的实际页面。Qt PDF 使用内存缓冲区，不构造整份页面位图。"""

from typing import Callable

from PySide6.QtCore import QBuffer, QIODevice, QPointF, QSignalBlocker
from PySide6.QtPdf import QPdfDocument
from PySide6.QtPdfWidgets import QPdfView
from PySide6.QtWidgets import QFrame, QHBoxLayout, QVBoxLayout, QWidget

from InstructionX_UIKit import T
from InstructionX_UIKit.components import Card, Dialog, SegmentedControl, SpinBox

from ..function.page_selection import DEFAULT_EDGE_PAGES, INVALID_PDF, PagePreview, PageRange
from .compare_dialog import size_dialog
from .controls import Caption, Tool

SIDE_WIDTH = 244
PAGE_WIDTH = 82
FULL = 0
FIT_PAGE = 0


class PageDialog(Dialog):
    """按页查看完整文档，选取首尾页时同步提示当前页是否包含在内。"""

    def __init__(self, tr: Callable, proof: PagePreview, parent: QWidget = None) -> None:
        super().__init__(parent, tr("page", "title"), tr("page", "save"), tr("page", "close"))
        self._tr = tr
        self._total = proof.total
        self._load(proof.pdf)
        self.set_content(self._build())
        self._update()
        size_dialog(self)

    def _load(self, pdf: bytes) -> None:
        """QPdfDocument 延迟取页，必须让设备随文档存活。"""
        self.view = QPdfView(self)
        self._doc = QPdfDocument(self.view)
        self._buffer = QBuffer(self._doc)
        self._buffer.setData(pdf)
        self._buffer.open(QIODevice.OpenModeFlag.ReadOnly)
        self._doc.load(self._buffer)
        if self._doc.pageCount() != self._total:
            self.deleteLater()
            raise OSError(INVALID_PDF)
        self.view.setFrameShape(QFrame.Shape.NoFrame)
        self.view.setPageMode(QPdfView.PageMode.SinglePage)
        self.view.setZoomMode(QPdfView.ZoomMode.FitInView)
        self.view.setDocument(self._doc)

    def _build(self) -> QWidget:
        body = QWidget(self)
        row = QHBoxLayout(body)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(T("layout.gutter"))
        preview = QVBoxLayout()
        preview.addLayout(self._toolbar())
        preview.addWidget(self.view, 1)
        row.addLayout(preview, 1)
        row.addWidget(self._side())
        self.view.pageNavigator().currentPageChanged.connect(self._sync)
        return body

    def _toolbar(self) -> QHBoxLayout:
        row = QHBoxLayout()
        self.previous = self._step("nav-arrow-left", "previous", -1)
        self.next = self._step("nav-arrow-right", "next", 1)
        self.page = SpinBox(1, self._total, 1, parent=self)
        self.page.setAccessibleName(self._tr("page", "jump"))
        self.page.setFixedWidth(PAGE_WIDTH)
        self.page.valueChanged.connect(self._go)
        total = Caption(self)
        total.setText(self._tr("page", "of", pages=self._total))
        for button in (self.previous, self.page, total, self.next):
            row.addWidget(button)
        row.addStretch(1)
        self.fit = SegmentedControl([self._tr("page", k) for k in ("paper", "width")], parent=self)
        self.fit.currentChanged.connect(self._zoom)
        row.addWidget(self.fit)
        return row

    def _step(self, icon: str, key: str, amount: int) -> Tool:
        button = Tool(icon, self)
        button.setToolTip(self._tr("page", key))
        button.setAccessibleName(button.toolTip())
        button.clicked.connect(lambda: self.page.stepBy(amount))
        return button

    def _zoom(self, index: int) -> None:
        mode = QPdfView.ZoomMode
        self.view.setZoomMode(mode.FitInView if index == FIT_PAGE else mode.FitToWidth)

    def _go(self, number: int) -> None:
        self.view.pageNavigator().jump(number - 1, QPointF())
        self.view.verticalScrollBar().setValue(0)
        self._zoom(self.fit.current())
        self._update()

    def _sync(self, index: int) -> None:
        with QSignalBlocker(self.page):
            self.page.setValue(index + 1)
        self._update()

    def _side(self) -> Card:
        card = Card(self._tr("page", "actual"), parent=self)
        card.setFixedWidth(SIDE_WIDTH)
        body = card.body_layout()
        title = Caption(card, 20, "text.primary", 650)
        title.setText(self._tr("page", "actual_count", pages=self._total))
        body.addWidget(title)
        self.current = Caption(card)
        body.addWidget(self.current)
        body.addSpacing(T("space.4"))
        self._selector(card)
        self.count = Caption(card, 15, "primary", 600)
        body.addWidget(self.count)
        self.note = Caption(card, 12)
        self.note.setWordWrap(True)
        body.addWidget(self.note)
        body.addStretch(1)
        body.addWidget(self._hint(card))
        return card

    def _hint(self, card: Card) -> Caption:
        hint = Caption(card, 12)
        hint.setWordWrap(True)
        hint.setText(self._tr("page", "hint"))
        return hint

    def _selector(self, card: Card) -> None:
        body = card.body_layout()
        label = Caption(card, 14, "text.primary", 600)
        label.setText(self._tr("page", "mode"))
        body.addWidget(label)
        self.mode = SegmentedControl([self._tr("page", k) for k in ("full", "edges")], parent=card)
        body.addWidget(self.mode)
        self.mode.currentChanged.connect(self._update)
        self.first = self._edge(card, "first")
        self.last = self._edge(card, "last")

    def _edge(self, card: Card, key: str) -> SpinBox:
        row = QHBoxLayout()
        label = Caption(card)
        label.setText(self._tr("page", key))
        row.addWidget(label, 1)
        spin = SpinBox(0, self._total, min(self._total, DEFAULT_EDGE_PAGES), parent=card)
        spin.setAccessibleName(label.text())
        spin.setFixedWidth(PAGE_WIDTH)
        spin.valueChanged.connect(self._update)
        row.addWidget(spin)
        card.body_layout().addLayout(row)
        return spin

    def selection(self) -> PageRange:
        """返回完整或首尾页选择，不回写 DOCX 模板。"""
        if self.mode.current() == FULL:
            return PageRange(self._total, 0)
        return PageRange(self.first.value(), self.last.value())

    def _update(self) -> None:
        """页数选择无效时阻止保存，仍可继续翻页。"""
        for control in (self.first, self.last):
            control.setEnabled(self.mode.current() != FULL)
        self.previous.setEnabled(self.page.value() > 1)
        self.next.setEnabled(self.page.value() < self._total)
        try:
            indices = self.selection().indices(self._total)
        except ValueError:
            indices = ()
        self.ok_button().setEnabled(bool(indices))
        self.count.setText(self._tr("page", "selected", count=len(indices)))
        key = "included" if self.page.value() - 1 in indices else "omitted"
        self.current.setText(self._tr("page", "current", number=self.page.value()) + " · " + self._tr("page", key))
        self.note.setVisible(self.mode.current() != FULL)
        self.note.setText(self._tr("page", "duplicate" if indices else "none"))

    def done(self, result: int) -> None:
        """关闭文档和设备，由视图在销毁时释放所属的文档对象。"""
        # 向 QPdfView 传入空文档会让 Qt 的链接模型尝试连接空对象。
        self.view.hide()
        self._doc.close()
        self._buffer.close()
        super().done(result)
