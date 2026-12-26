"""项目级排除模式编辑和匹配数量预览。"""

from typing import Callable

from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import QHBoxLayout

from InstructionX_UIKit.components import Button, Card, TextArea

from ..function.exclusions import COMMON_EXCLUSIONS, PATTERN_LENGTH, PATTERN_LIMIT, Exclusions
from .controls import Caption

APPLY_DELAY_MS = 180
INPUT_ROWS = 7


class ExclusionPanel(Card):
    """在当前扫描的路径索引上合并编辑并更新排除计数。"""

    changed = Signal()

    def __init__(self, tr: Callable, files: list[str], patterns: tuple[str, ...], parent=None) -> None:
        super().__init__(tr("file_type", "exclude"), parent=parent)
        self._tr = tr
        self._files = files
        self._timer = QTimer(self, interval=APPLY_DELAY_MS, singleShot=True)
        self._timer.timeout.connect(self._evaluate)
        self.error = ""
        self.patterns = patterns
        self.counts = {}
        self.editor = TextArea(placeholder=tr("file_type", "example"), min_rows=INPUT_ROWS, parent=self)
        self.editor.setAccessibleName(tr("file_type", "exclude"))
        self.editor.setAcceptRichText(False)
        self.editor.setPlainText("\n".join(patterns))
        self.editor.textChanged.connect(self._pending)
        self._build()
        self._evaluate()

    def _build(self) -> None:
        self.preset = Button(self._tr("file_type", "presets"), parent=self)
        self.clear = Button(self._tr("file_type", "clear_patterns"), variant="text", parent=self)
        self.preset.setToolTip(self._tr("file_type", "preset_hint"))
        self.preset.clicked.connect(self._add_presets)
        self.clear.clicked.connect(self.editor.clear)
        buttons = QHBoxLayout()
        buttons.addWidget(self.preset)
        buttons.addWidget(self.clear)
        buttons.addStretch(1)
        self.body_layout().addLayout(buttons)
        self.body_layout().addWidget(self.editor)
        hint = Caption(self, 12)
        hint.setWordWrap(True)
        hint.setText(self._tr("file_type", "rules_hint"))
        self.body_layout().addWidget(hint)
        self.body_layout().addStretch(1)

    def _add_presets(self) -> None:
        """保留现有输入，只追加尚未出现的推荐项。"""
        present = {line.strip().casefold() for line in self.editor.toPlainText().splitlines()}
        added = [pattern for pattern in COMMON_EXCLUSIONS if pattern.casefold() not in present]
        if added:
            lines = [self.editor.toPlainText().rstrip(), *added]
            self.editor.setPlainText("\n".join(filter(None, lines)))

    def _pending(self) -> None:
        self.error = self._tr("file_type", "recount")
        self._timer.start()
        self.changed.emit()

    def _evaluate(self) -> None:
        """输入无效时不能沿用旧计数确认。重选类型复用最近一次匹配的统计。"""
        self._timer.stop()
        self.clear.setEnabled(bool(self.editor.toPlainText()))
        try:
            rules = Exclusions(self.editor.toPlainText().splitlines())
        except ValueError:
            self.error = self._tr("file_type", "invalid", limit=PATTERN_LIMIT, length=PATTERN_LENGTH)
        else:
            self.error = ""
            self.patterns = rules.patterns
            self.counts = rules.excluded_counts(self._files)
        self.changed.emit()
