"""以字符宽度估算 A4 版面压力。仅用于提前发现折行，不冒充 Word 实际分页。"""

import math
import unicodedata
from dataclasses import dataclass, field

from .document_options import PAGE_HEIGHT_CM, PAGE_WIDTH_CM, DocumentOptions
from .operation import checkpoint

POINTS_PER_CM = 72.0 / 2.54
MONO_WIDTH_RATIO = 0.55
LINE_HEIGHT_RATIO = 1.34
TITLE_ROWS = 3
HEADING_ROWS = 2
TAB_COLUMNS = 4
MAX_EXAMPLES = 20


@dataclass(frozen=True, slots=True)
class LayoutEstimate:
    """逻辑源码行、正文段落、估计折行、长行样例与估计页数。"""

    nonempty: int
    rows: int
    wrapped: int
    pages: int
    columns: int
    examples: tuple[tuple[str, int], ...]


def _width(text: str) -> int:
    """按东亚宽字符与四列制表位近似测量代码，组合重音不占单独列。"""
    expanded = text.expandtabs(TAB_COLUMNS)
    if expanded.isascii():
        return len(expanded)
    return sum(2 if unicodedata.east_asian_width(ch) in {"W", "F"} else 1
               for ch in expanded if not unicodedata.combining(ch))


@dataclass(slots=True)
class LineMetrics:
    """只记录列宽直方图与少量文件定位，模板变动不必重复扫描整份源码。"""

    nonempty: int = 0
    files: int = 0
    widths: dict[int, int] = field(default_factory=dict)
    examples: dict[int, list[tuple[str, int]]] = field(default_factory=dict)

    def add(self, path: str, text: str) -> None:
        """计入实际写出的段落，包括原文保留的空行。"""
        self.files += 1
        for number, line in enumerate(text.split("\n"), 1):
            width = _width(line)
            self.nonempty += int(bool(line.strip()))
            self.widths[width] = self.widths.get(width, 0) + 1
            examples = self.examples.setdefault(width, [])
            if len(examples) < MAX_EXAMPLES:
                examples.append((path, number))
        checkpoint()

    def estimate(self, options: DocumentOptions) -> LayoutEstimate:
        """按宽度与行高估算，不假设指定字体必定可用。"""
        width = PAGE_WIDTH_CM - options.margin_left - options.margin_right
        height = PAGE_HEIGHT_CM - options.margin_top - options.margin_bottom
        columns = max(1, int(width * POINTS_PER_CM / (options.font_size * MONO_WIDTH_RATIO)))
        line_height = options.font_size * LINE_HEIGHT_RATIO * options.line_spacing
        per_page = max(1, int(height * POINTS_PER_CM / line_height))
        rows = sum(max(1, math.ceil(w / columns)) * n for w, n in self.widths.items())
        wrapped = sum(n for w, n in self.widths.items() if w > columns)
        extra = TITLE_ROWS * options.project_title + HEADING_ROWS * self.files * options.file_titles
        pages = math.ceil((rows + extra) / per_page) if self.files else 0
        if options.contents and self.files:
            pages += math.ceil((self.files + HEADING_ROWS) / per_page)
        return LayoutEstimate(self.nonempty, rows, wrapped, pages, columns, self._longest(columns))

    def _longest(self, columns: int) -> tuple[tuple[str, int], ...]:
        locations = []
        for width in sorted(self.examples, reverse=True):
            if width <= columns or len(locations) >= MAX_EXAMPLES:
                break
            locations.extend(self.examples[width])
        return tuple(locations[:MAX_EXAMPLES])
