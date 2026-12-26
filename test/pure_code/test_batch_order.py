"""批量移动顺序与筛选对话框。"""

import pytest

from pure_code.function.file_order import Movement, move_paths
from pure_code.ui.sort_dialog import SortDialog


@pytest.mark.parametrize("movement,expected", [
    (Movement.TOP, "bcfade"), (Movement.BOTTOM, "adebcf"),
    (Movement.UP, "bcadfe"), (Movement.DOWN, "adbcef"),
])
def test_disjoint_groups(movement, expected):
    """相邻选区作整体移动，不连续选区保留内部顺序，原列表不变。"""
    paths = list("abcdef")
    assert move_paths(paths, set("bcf"), movement) == list(expected)
    assert paths == list("abcdef")
    assert move_paths(paths, set(), movement) == paths
    assert move_paths(paths, set(paths), movement) == paths


def test_filtered_selection_returns_full_order(widget):
    """隐藏项不被错误挪动，批量移动后显示完整清单且保留选区。"""
    files = ["x.py", "a.C", "b.py", "y.c", "end.rs"]
    dialog = SortDialog(widget._tr, files, files, widget)
    dialog._search.setText(".c")
    dialog._filter()
    assert dialog._list.item(0).isHidden()
    assert not dialog._list.dragEnabled()
    for row in [1, 3]:
        dialog._list.item(row).setSelected(True)
    dialog._move(Movement.TOP)
    assert dialog.ordered_files() == ["a.C", "y.c", "x.py", "b.py", "end.rs"]
    assert len(dialog._list.selectedItems()) == 2
    assert dialog._list.dragEnabled() and not dialog._search.text()
    dialog._move(Movement.BOTTOM)
    assert dialog.ordered_files()[-2:] == ["a.C", "y.c"]
