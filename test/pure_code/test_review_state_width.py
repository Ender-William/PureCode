"""空文件筛选状态列的宽窄屏适配和兼容调用。"""

from PySide6.QtCore import QCoreApplication

from pure_code.function.manifest import Choice, Entry
from pure_code.function.source_reader import EmptyKind, Issue, Source
from pure_code.ui.review_table import (
    FILTER_EMPTY, INDEX_STATE, STATE_MAX_WIDTH, STATE_MIN_WIDTH, ReviewTable,
)


def _english_table(qt_app, translator):
    """独立打开清单，直接按既有的 entries 参数提供两类空内容。"""
    table = ReviewTable(translator("en"))
    table.retranslate()
    rows = (
        Entry("zero.py", "Python", Source(), "", (Issue.EMPTY,), False, Choice(),
              empty_kind=EmptyKind.ZERO_BYTES),
        Entry("notes.py", "Python", Source("# demo", "utf-8"), "", (Issue.EMPTY,), False, Choice(),
              empty_kind=EmptyKind.AFTER_CLEANUP),
    )
    table.resize(800, 340)
    table.show()
    table.populate(rows)
    QCoreApplication.processEvents()
    return table


def test_status_width_follows_layout_and_preserves_user_drag(qt_app, translator):
    """当前页文字决定建议列宽，窄窗回收空间，同一宽度区间不覆盖用户拖动。"""
    view = _english_table(qt_app, translator)
    try:
        width = view.table.sizeHintForColumn(INDEX_STATE)
        assert view.table.columnWidth(INDEX_STATE) == max(STATE_MIN_WIDTH, min(STATE_MAX_WIDTH, width))
        view.table.setColumnWidth(INDEX_STATE, 171)
        view.resize(825, 340)
        QCoreApplication.processEvents()
        assert view.table.columnWidth(INDEX_STATE) == 171
        view.resize(360, 340)
        QCoreApplication.processEvents()
        assert view.table.columnWidth(INDEX_STATE) == STATE_MIN_WIDTH
        view.mode.set_current(FILTER_EMPTY, animate=False)
        assert view.mode.current_text() == "Empty (1)" and view.table.rowCount() == 1
    finally:
        view.close()
        view.deleteLater()
