"""原生 UIKit 的空源标记、清单筛选、重查、范围切换与导出拦截。"""

import codecs
from pathlib import Path
from unittest.mock import Mock, patch

import pytest
from docx import Document
from PySide6.QtCore import QCoreApplication, QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QSplitter

from pure_code.function.manifest import Action, Choice
from pure_code.function.source_reader import EmptyKind
from pure_code.service import PureCodeService
from pure_code.ui.main_widget import Dialog, Message, RIGHT_PANEL_MIN_WIDTH
from pure_code.ui.review_panel import ACTIONS
from pure_code.ui.review_table import FILTER_EMPTY, FILTER_ISSUES, INDEX_STATE, PAGE_SIZE


@pytest.fixture
def workspace(widget, monkeypatch, tmp_path):
    """只替代对话框、日志和任务管理，使用真实扫描、检查与输出。"""
    monkeypatch.setattr("pure_code.service.LoggerManager", Mock)
    widget._service = PureCodeService()
    widget._services.task_manager = None
    widget._ask_output_path = Mock(return_value=str(tmp_path / "output.docx"))
    root = tmp_path / "demo"
    root.mkdir()
    for path, data in {
        ".env": b"", "data.py": b"answer = 42", "only.py": b"# note", "init.py": b"",
        "blank.py": b"\t\r\n", "bad.py": b"\0", "mark.js": codecs.BOM_UTF16_LE,
    }.items():
        (root / path).write_bytes(data)
    scan = widget._service.scan_project(root)
    widget._load_project(scan, set(scan.extension_counts))
    with patch.object(Dialog, "info"), patch.object(Message, "info"), patch.object(Message, "warning"):
        yield widget


def _filter_empty(view):
    """通过真实鼠标事件激活最后一个筛选项。"""
    view.show()
    mode = view._settings_panel.review.files.mode
    QCoreApplication.processEvents()
    assert mode.isVisible() and mode.width() >= mode.sizeHint().width()
    QTest.mouseClick(mode, Qt.MouseButton.LeftButton, pos=QPoint(mode.width() - 12, mode.height() // 2))
    assert mode.current() == FILTER_EMPTY


def test_scan_check_filter_and_locate(workspace):
    """标记不会改名或触发勾选变化，空文件过滤可组合路径搜索并定位。"""
    tree, panel = workspace._tree_panel, workspace._settings_panel.review
    original = tree.checked_files()
    assert set(tree._empty_files) == {".env", "init.py"}
    assert "0 B" in tree._paths["init.py"].text(0)
    changed = Mock()
    tree.checked_changed.connect(changed)
    panel.check.click()
    _filter_empty(workspace)
    assert panel.files.mode.current_text() == workspace._tr("review", "empty_files", count=4)
    assert [row.path for row in panel.files._shown] == [".env", "blank.py", "init.py", "mark.js"]
    assert "0 B" in panel.files.table.item(0, INDEX_STATE).text()
    assert "可能含私密配置" in panel.files.table.item(0, INDEX_STATE).toolTip()
    panel.files.search.setText("MaRK")
    assert panel.files.table.rowCount() == 1 and panel.decisions._entry.path == "mark.js"
    panel.decisions.focus_file.click()
    assert tree._tree.currentItem() == tree._paths["mark.js"]
    assert tree.checked_files() == original
    changed.assert_not_called()


def test_empty_and_comment_only_actions(workspace):
    """空源不打开空白对照，纯注释独立展示且允许保留原文导出。"""
    review = workspace._settings_panel.review
    review.check.click()
    review.files.mode.set_current(FILTER_EMPTY, animate=False)
    assert not review.decisions.compare.isEnabled()
    with patch("pure_code.ui.review_session.CompareDialog") as dialog:
        review.files.table.cellActivated.emit(0, 0)
        dialog.assert_not_called()
        Message.info.assert_called_once_with(workspace._settings_panel, workspace._tr("review", "empty_source"))
    review.files.mode.set_current(FILTER_ISSUES, animate=False)
    review.files.search.setText("only.py")
    assert review.decisions.compare.isEnabled()
    assert workspace._tr("issue", "empty") in review.files.table.item(0, INDEX_STATE).text()
    workspace._review._change("only.py", Choice(Action.ORIGINAL))
    assert workspace._review.report.empty_files == 4
    workspace._header.export.click()
    paragraphs = [p.text for p in Document(workspace._ask_output_path.return_value).paragraphs]
    assert paragraphs == ["demo", "data.py", "answer = 42", "only.py", "# note"]


def test_recheck_updates_tree_and_status(workspace):
    """空文件写入源码、正常文件清空后重新检查，同步刷新提示和筛选。"""
    root = Path(workspace._project_root)
    tree, panel = workspace._tree_panel, workspace._settings_panel
    panel.review.check.click()
    panel.review.files.mode.set_current(FILTER_EMPTY, animate=False)
    (root / "init.py").write_bytes(b"changed = True")
    (root / "blank.py").write_bytes(b"n = 1")
    (root / "data.py").write_bytes(b"")
    panel.recheck.click()
    assert tree._paths["init.py"].text(0) == "init.py" and not tree._paths["init.py"].toolTip(0)
    assert tree._empty_files["data.py"] == EmptyKind.ZERO_BYTES
    assert panel.review.files.mode.current() == FILTER_EMPTY
    assert panel.review.files.table.rowCount() == 3
    assert panel.review.files.mode.current_text() == workspace._tr("review", "empty_files", count=3)
    assert panel._progress_label.toolTip() == workspace._tr("review", "complete_empty", count=2, skipped=5, empty=3)


def test_all_empty_blocks_preview_and_save(workspace):
    """纯空选择清晰说明原因，首次检查和重复预览、导出均不触发写文件。"""
    tree = workspace._tree_panel
    tree.clear_all.click()
    for name in ["init.py", "mark.js", "blank.py"]:
        tree._paths[name].setCheckState(0, Qt.CheckState.Checked)
    tree.flush()
    with patch.object(workspace._service, "preview_document") as preview:
        workspace._header.export.click()
        workspace._settings_panel.preview.click()
        workspace._header.export.click()
        preview.assert_not_called()
    workspace._ask_output_path.assert_not_called()
    assert Message.warning.call_count == 3
    assert all(call.args[1] == workspace._tr("review", "all_empty") for call in Message.warning.call_args_list)
    assert workspace._review.report.empty_files == 3


def test_filters_reset_and_marks_do_not_leak(workspace, tmp_path):
    """同一项目重筛保留已知空白标记，新项目同名文件不沿用旧分类。"""
    panel = workspace._settings_panel.review
    panel.check.click()
    tree = workspace._tree_panel
    assert "仅含空白" in tree._paths["blank.py"].text(0)
    workspace._load_project(workspace._scan, {".js"})
    workspace._load_project(workspace._scan, {".py"})
    assert "仅含空白" in tree._paths["blank.py"].text(0)
    other = tmp_path / "other"
    other.mkdir()
    (other / "blank.py").write_bytes(b"y = 1")
    workspace._load_project(workspace._service.scan_project(other), {".py"})
    assert not tree._empty_files and tree._paths["blank.py"].text(0) == "blank.py"
    panel.check.click()
    panel.files.mode.set_current(FILTER_EMPTY, animate=False)
    assert panel.files.table.empty_text() == workspace._tr("review", "no_empty")
    assert panel.decisions._entry is None and panel.files.table.rowCount() == 0
    panel.files.search.setText("file")
    assert panel.files.table.empty_text() == workspace._tr("review", "no_match")


def test_bilingual_narrow_layout(workspace, translator):
    """最窄分栏的筛选器可见，切语言不丢掉搜索、选中项或空源数量。"""
    workspace.resize(690, 530)
    workspace.show()
    workspace.findChild(QSplitter).setSizes([600, RIGHT_PANEL_MIN_WIDTH])
    panel = workspace._settings_panel
    panel.review.check.click()
    _filter_empty(workspace)
    files = panel.review.files
    files.search.setText("blank")
    workspace._i18n.tr = translator("en")
    workspace._retranslate_ui()
    QCoreApplication.processEvents()
    assert files.mode.current_text() == "Empty (4)" and files.search.text() == "blank"
    assert files.mode.width() >= files.mode.sizeHint().width()
    assert files.search.geometry().right() < files.mode.x()
    assert "Whitespace only" in workspace._tree_panel._paths["blank.py"].text(0)
    assert "Whitespace only" in panel.review.decisions.path.toolTip()
    assert panel._progress_label.toolTip() == workspace._tr("review", "complete_empty", count=1, skipped=6, empty=4)


def test_empty_file_pagination(workspace):
    """专用筛选跨页，重新检查仍停留在当前文件。"""
    root = Path(workspace._project_root)
    for index in range(PAGE_SIZE):
        (root / f"zero_{index:03d}.py").touch()
    workspace._load_project(workspace._service.scan_project(root), {".py"})
    panel = workspace._settings_panel
    panel.review.check.click()
    files = panel.review.files
    files.mode.set_current(FILTER_EMPTY, animate=False)
    assert files.table.rowCount() == PAGE_SIZE
    files.pager.set_current(2)
    assert files.table.rowCount() == 2
    selected = panel.review.decisions._entry.path
    panel.recheck.click()
    assert files.pager.current() == 2 and panel.review.decisions._entry.path == selected


def test_same_scan_plan_keeps_checked_metadata(workspace):
    """在同次扫描上切换方案不能用旧文件大小覆盖最新复查结果。"""
    tree, scan = workspace._tree_panel, workspace._scan
    plan = workspace._snapshot()
    (Path(scan.root) / "init.py").write_bytes(b"value = 1")
    workspace._settings_panel.review.check.click()
    expected = dict(tree._empty_files)
    assert "init.py" not in expected and expected["blank.py"] == EmptyKind.WHITESPACE
    workspace._apply_plan(scan, plan)
    assert tree._empty_files == expected
    assert tree._paths["init.py"].text(0) == "init.py"
    assert "仅含空白" in tree._paths["blank.py"].text(0)


@pytest.mark.parametrize("path,include,encoding", [
    ("init.py", False, False), ("mark.js", False, False),
    ("blank.py", False, True), ("only.py", True, True), ("data.py", True, True),
])
def test_empty_action_restrictions_are_per_row(workspace, path, include, encoding):
    """空源禁止强行纳入、保留原文，其他文件可用操作保持不变。"""
    review = workspace._settings_panel.review
    review.check.click()
    review.files.search.setText(path)
    detail = review.decisions
    assert detail._entry.path == path
    for action in (Action.INCLUDE, Action.ORIGINAL):
        assert detail.action.model().item(ACTIONS.index(action)).isEnabled() == include
    assert detail.action.model().item(ACTIONS.index(Action.EXCLUDE)).isEnabled()
    assert detail.encoding.isEnabled() == encoding
    assert detail.compare.isEnabled() == include
