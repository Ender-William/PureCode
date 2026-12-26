"""项目筛选面板的联动状态、规则合并，以及恢复后不重新勾选原本排除的文件。"""

from unittest.mock import Mock, patch

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QDialog

from pure_code.function.exclusions import COMMON_EXCLUSIONS
from pure_code.function.project_plan import ProjectPlan
from pure_code.service import PureCodeService
from pure_code.ui.exclusion_panel import APPLY_DELAY_MS
from pure_code.ui.file_type_dialog import FileTypeDialog


@pytest.fixture
def workspace(widget, tmp_path, monkeypatch):
    """真实目录和项目快照。"""
    monkeypatch.setattr("pure_code.service.LoggerManager", Mock)
    widget._service = PureCodeService()
    (tmp_path / "Vendor").mkdir()
    for path in ("app.py", "lib.py", "Vendor/file.py", "app.min.js", "index.js", "other.txt"):
        (tmp_path / path).write_bytes(b"call()")
    scan = widget._service.scan_project(tmp_path)
    widget._load_project(scan, scan.recognized)
    return widget


@pytest.fixture(params=["zh", "en"])
def dialog(workspace, request, translator):
    """载入五个匹配类型的文件，检查中英文数量提示。"""
    scan = workspace._scan
    return FileTypeDialog(translator(request.param), scan.extension_counts, workspace,
                          recognized=scan.recognized, selected=scan.recognized, files=scan.files)


def test_presets_preserve_input_and_recalculate(dialog):
    """编辑期间禁止确认，无重复追加，清空时恢复全部已选类型。"""
    panel = dialog.exclusions
    panel.editor.setPlainText("lib.py\nVENDOR/")
    assert not dialog.ok_button().isEnabled()
    panel.preset.click()
    panel.preset.click()
    QTest.qWait(APPLY_DELAY_MS * 2)
    assert len(dialog.selected_patterns()) == len(COMMON_EXCLUSIONS) + 1
    assert dialog._summary.text() == dialog._tr("file_type", "filtered", types=2, excluded=3, remaining=2)
    dialog._boxes[".js"].click()
    assert dialog._summary.text() == dialog._tr("file_type", "filtered", types=1, excluded=2, remaining=1)
    panel.clear.click()
    panel._evaluate()
    assert dialog.ok_button().isEnabled() and not dialog.selected_patterns()


def test_invalid_empty_and_recovery(dialog):
    """无效路径、排除后零文件和清空类型都不能提交。"""
    panel = dialog.exclusions
    for invalid in ("../out", "D:/test", "**", "*.py\n*.js"):
        panel.editor.setPlainText(invalid)
        panel._evaluate()
        assert not dialog.ok_button().isEnabled()
    panel.editor.setPlainText("*.js")
    panel._evaluate()
    assert dialog.ok_button().isEnabled()
    dialog._set_all(False)
    assert not dialog.ok_button().isEnabled()
    dialog._source_button.click()
    assert dialog.ok_button().isEnabled()


def _configure(workspace, text: str, accepted: bool = True):
    def edit(dialog):
        assert dialog.selected_patterns() == workspace._memory.patterns
        dialog.exclusions.editor.setPlainText(text)
        dialog.exclusions._evaluate()
        assert dialog.ok_button().isEnabled()
        return QDialog.DialogCode.Accepted if accepted else QDialog.DialogCode.Rejected

    with patch.object(FileTypeDialog, "exec", edit):
        workspace._tree_panel.filter.click()


def test_refilter_persists_and_cancel_preserves_state(workspace):
    """临时隐藏文件不改变原有手动勾选，规则进入项目方案，取消不影响工作区。"""
    tree = workspace._tree_panel
    tree._paths["lib.py"].setCheckState(0, Qt.CheckState.Unchecked)
    _configure(workspace, "vendor/\n*.min.js\nlib.py")
    assert tree.checked_files() == ["app.py", "index.js"]
    assert tree.checked_count() == len(tree._paths) == 2
    plan = ProjectPlan.parse(workspace._snapshot().dump())
    assert plan.patterns == ("vendor/", "*.min.js", "lib.py")
    _configure(workspace, "", False)
    assert workspace._memory.patterns == plan.patterns
    _configure(workspace, "")
    assert "lib.py" in tree._paths and "lib.py" not in tree.checked_files()
    assert "Vendor/file.py" in tree.checked_files()
    workspace._apply_plan(workspace._scan, plan)
    assert tree.checked_files() == ["app.py", "index.js"]
    assert workspace._memory.patterns == plan.patterns
