"""大目录勾选事件、筛选和自定义顺序的回归测试。"""

from unittest.mock import Mock

import pytest
from PySide6.QtCore import QCoreApplication, Qt

from pure_code.function.file_order import ordered_selection
from pure_code.ui.main_widget import _UiState


def test_parent_change_coalesces_and_selection_is_immediate(widget):
    """800 个叶子的选择同步可读，事件循环仅分发一次。"""
    panel = widget._tree_panel
    paths = [f"src/module_{i}.py" for i in range(800)]
    panel.load_files(paths)
    notify = Mock()
    panel.checked_changed.connect(notify)
    parent = panel._tree.topLevelItem(0)
    parent.setCheckState(0, Qt.CheckState.Unchecked)
    assert panel.checked_count() == 0 and panel.checked_files() == []
    QCoreApplication.processEvents()
    notify.assert_called_once()
    parent.child(0).setCheckState(0, Qt.CheckState.Checked)
    assert panel.checked_files() == [paths[0]]
    assert parent.checkState(0) == Qt.CheckState.PartiallyChecked
    panel.flush()
    QCoreApplication.processEvents()
    assert notify.call_count == 2


def test_search_batch_and_locate(widget):
    """搜索只过滤显示，批量清空保留未命中项，定位可找回隐藏文件。"""
    panel = widget._tree_panel
    files = ["code/one.py", "code/sub/two.js", "data/config.yml"]
    panel.load_files(files)
    widget._set_state(_UiState.READY)
    panel._search.setText(".PY")
    panel.clear_all.click()
    assert panel.checked_files() == files[1:]
    assert panel._paths[files[1]].isHidden()
    panel.select_all.click()
    assert panel.checked_files() == files
    panel.locate(files[1])
    assert panel._search.text() == ""
    assert panel._tree.currentItem() is panel._paths[files[1]]
    panel.clear_all.click()
    assert not widget._actions["start_export"].isEnabled()
    assert not widget._actions["sort_files"].isEnabled()


def test_replace_tree_while_pending(widget):
    """重建时清除等待刷新的旧目录事件。"""
    panel = widget._tree_panel
    panel.load_files(["old.py"])
    panel._paths["old.py"].setCheckState(0, Qt.CheckState.Unchecked)
    notify = Mock()
    panel.checked_changed.connect(notify)
    panel.load_files(["new.py", "add.py"], checked={"new.py", "gone.py"})
    QCoreApplication.processEvents()
    assert panel.checked_files() == ["new.py"]
    notify.assert_called_once()


@pytest.mark.parametrize("checked,order,expected", [
    ([], ["a"], []), (["b", "a"], None, ["b", "a"]),
    (["a", "b", "c"], ["c", "gone", "a"], ["c", "a", "b"]),
    (["a", "b", "c"], ["c", "b", "a"], ["c", "b", "a"]),
])
def test_order_merge(checked, order, expected):
    """移除后重选可恢复原位置，新选项按默认顺序追加。"""
    assert ordered_selection(checked, order) == expected
