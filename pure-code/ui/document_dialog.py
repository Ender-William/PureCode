"""使用 UIKit 表单编辑 A4 模板，并随参数更新折行估计。"""

from typing import Callable

from PySide6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QScrollArea, QVBoxLayout, QWidget

from InstructionX_UIKit import T
from InstructionX_UIKit.components import (
    Button, Card, CheckBox, Dialog, DoubleSpinBox, FormLayout, LineEdit, Message,
)

from ..function.document_options import (
    FONT_BOUNDS, MARGIN_BOUNDS, SHORT_LIMIT, SPACING_BOUNDS, TEXT_LIMIT,
    DocumentOptions, compact_template,
)
from ..function.layout_estimate import LineMetrics
from .compare_dialog import size_dialog
from .controls import Caption, Elided

TEMPLATE_WIDTH = 884
TEMPLATE_HEIGHT = 704
TEXT_FIELDS = ("software", "version", "header", "footer")
FLAGS = ("project_title", "file_titles", "contents", "page_numbers")
MARGINS = ("margin_top", "margin_bottom", "margin_left", "margin_right")
GRID_COLUMNS = 2
HALF_POINT = 0.5
DECIMAL_STEP = 0.1
SPACING_STEP = 0.05


class DocumentDialog(Dialog):
    """一次编辑独立于已保存模板，确认后才同步主界面与项目记录。"""

    def __init__(self, tr: Callable, project: str, options: DocumentOptions,
                 metrics: LineMetrics | None, parent=None) -> None:
        super().__init__(parent, tr("word", "title"), tr("word", "apply"), tr("dialog", "cancel"))
        self._tr = tr
        self._metrics = metrics
        self._project = project
        self._edits = {}
        self._numbers = {}
        self._checks = {}
        area = QScrollArea(self)
        area.setFrameShape(QFrame.Shape.NoFrame)
        area.setWidgetResizable(True)
        area.setWidget(self._build())
        self.set_content(area)
        self._populate(options)
        self._watch()
        size_dialog(self, TEMPLATE_WIDTH, TEMPLATE_HEIGHT)

    def _build(self) -> QWidget:
        body = QWidget(self)
        layout = QVBoxLayout(body)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(T("layout.gutter"))
        layout.addLayout(self._presets())
        panels = QHBoxLayout()
        panels.setSpacing(T("layout.gutter"))
        panels.addWidget(self._details(), 1)
        panels.addWidget(self._paper(), 1)
        layout.addLayout(panels, 1)
        layout.addWidget(self._estimate_card())
        return body

    def _presets(self) -> QHBoxLayout:
        row = QHBoxLayout()
        name = Elided(self, 15, "text.primary", 600)
        name.display(self._project)
        row.addWidget(name, 1)
        for key, factory in (("standard", DocumentOptions), ("compact", compact_template)):
            button = Button(self._tr("word", key), parent=self)
            button.clicked.connect(lambda _checked=False, get=factory: self._populate(get(), preset=True))
            row.addWidget(button)
        return row

    def _details(self) -> Card:
        card = Card(self._tr("word", "identity"), parent=self)
        form = FormLayout()
        for key in TEXT_FIELDS:
            self._add_text(form, key)
        self._edits["software"].setPlaceholderText(self._project)
        card.body_layout().addLayout(form)
        hint = Caption(card, 12)
        hint.setWordWrap(True)
        hint.setText(self._tr("word", "fields", name="{name}", version="{version}", project="{project}"))
        card.body_layout().addWidget(hint)
        grid = QGridLayout()
        for index, key in enumerate(FLAGS):
            self._checks[key] = CheckBox(self._tr("word", key), parent=card)
            grid.addWidget(self._checks[key], *divmod(index, GRID_COLUMNS))
        card.body_layout().addLayout(grid)
        card.body_layout().addStretch(1)
        return card

    def _add_text(self, form: FormLayout, key: str) -> None:
        control = LineEdit(clearable=True, parent=self)
        control.setMaxLength(SHORT_LIMIT if key in ("version", "font") else TEXT_LIMIT)
        self._edits[key] = control
        form.add_row(self._tr("word", key), control)

    def _paper(self) -> Card:
        card = Card(self._tr("word", "paper"), parent=self)
        form = FormLayout()
        self._add_text(form, "font")
        self._numbers["font_size"] = DoubleSpinBox(*FONT_BOUNDS, step=HALF_POINT, decimals=1, suffix=" pt")
        self._numbers["line_spacing"] = DoubleSpinBox(*SPACING_BOUNDS, step=SPACING_STEP)
        for key, spin in self._numbers.items():
            form.add_row(self._tr("word", key), spin)
        card.body_layout().addLayout(form)
        label = Caption(card, 13, "text.primary", 600)
        label.setText(self._tr("word", "margin"))
        card.body_layout().addWidget(label)
        card.body_layout().addLayout(self._margin_grid())
        card.body_layout().addStretch(1)
        return card

    def _margin_grid(self) -> QGridLayout:
        grid = QGridLayout()
        for index, key in enumerate(MARGINS):
            label = Caption(self)
            label.setText(self._tr("word", key))
            control = DoubleSpinBox(*MARGIN_BOUNDS, step=DECIMAL_STEP, decimals=2)
            control.setAccessibleName(label.text())
            self._numbers[key] = control
            row, column = divmod(index, GRID_COLUMNS)
            grid.addWidget(label, row, column * GRID_COLUMNS)
            grid.addWidget(control, row, column * GRID_COLUMNS + 1)
        return grid

    def _estimate_card(self) -> Card:
        card = Card(self._tr("word", "layout_check"), parent=self)
        self._counts = Caption(card, 15, "primary", 600)
        self._wrapped = Caption(card)
        self._sample = Elided(card, 12)
        self._note = Caption(card, 12)
        self._note.setWordWrap(True)
        for item in (self._counts, self._wrapped, self._sample, self._note):
            card.body_layout().addWidget(item)
        return card

    def _populate(self, options: DocumentOptions, preset: bool = False) -> None:
        """切换预设保留用户输入的软件标识，不替换为演示文字。"""
        values = options.dump()
        for key, edit in self._edits.items():
            if preset and key in ("software", "version"):
                continue
            edit.setText(values[key])
        for key, spin in self._numbers.items():
            spin.setValue(values[key])
        for key, check in self._checks.items():
            check.setChecked(values[key])
        self._update_estimate()

    def _watch(self) -> None:
        for field in self._edits.values():
            field.textChanged.connect(self._update_estimate)
        for spin in self._numbers.values():
            spin.valueChanged.connect(self._update_estimate)
        for check in self._checks.values():
            check.toggled.connect(self._update_estimate)

    def options(self) -> DocumentOptions:
        """返回经业务层验证的模板，无效输入抛出 ValueError。"""
        values = {key: edit.text() for key, edit in self._edits.items()}
        values.update({key: spin.value() for key, spin in self._numbers.items()})
        values.update({key: box.isChecked() for key, box in self._checks.items()})
        values["contents_title"] = self._tr("word", "contents_title")
        return DocumentOptions.parse(values)

    def _update_estimate(self) -> None:
        """只对检查完成的清单做估算，不在主线程读取磁盘。"""
        try:
            options = self.options()
        except ValueError:
            self._set_hint("invalid")
            return
        if self._metrics is None or not self._metrics.files:
            self._set_hint("estimate_hint")
            return
        self._render_estimate(options)

    def _set_hint(self, key: str) -> None:
        self._note.setText(self._tr("word", key))
        for item in (self._counts, self._wrapped, self._sample):
            item.hide()

    def _render_estimate(self, options: DocumentOptions) -> None:
        self._counts.show()
        self._wrapped.show()
        result = self._metrics.estimate(options)
        self._counts.setText(self._tr("word", "metrics", lines=result.nonempty,
                                      rows=result.rows, pages=result.pages))
        self._wrapped.setText(self._tr("word", "wrapped", count=result.wrapped, columns=result.columns))
        self._note.setText(self._tr("word", "actual_hint"))
        self._sample.setVisible(bool(result.examples))
        if result.examples:
            path, number = result.examples[0]
            self._sample.display(self._tr("word", "long_sample", path=path, line=number))

    def accept(self) -> None:
        """拦截不合法的版式，不关闭当前编辑。"""
        try:
            self.options()
        except ValueError:
            Message.warning(self, self._tr("word", "invalid"))
            return
        super().accept()
