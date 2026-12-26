"""真实 Qt 布局覆盖窄窗、分栏拖动、清单日志切换及键盘提示。"""

import pytest
from PySide6.QtCore import QCoreApplication
from PySide6.QtWidgets import QSplitter

from pure_code.function.manifest import Choice, Entry, Manifest
from pure_code.function.source_reader import Source
from pure_code.ui.main_widget import RIGHT_PANEL_MIN_WIDTH, _UiState


@pytest.fixture(params=["zh", "en"])
def workspace(widget, translator, request):
    """带有当前项的双语项目，检查最窄分栏。"""
    widget._i18n.tr = translator(request.param)
    widget._project_root = "C:/Project"
    widget._tree_panel.load_files(["src/app.py"])
    widget._set_state(_UiState.READY)
    widget._retranslate_ui()
    row = Entry("src/app.py", "Python", Source("x", "utf-8"), "x", (), True, Choice())
    widget._review.show(Manifest((row,), "v1"), False)
    widget.resize(690, 530)
    widget.show()
    widget.findChild(QSplitter).setSizes([600, RIGHT_PANEL_MIN_WIDTH])
    QCoreApplication.processEvents()
    return widget


def test_actions_never_overlap_and_recover_text(workspace):
    """最小分栏内编码选择和取舍框互不覆盖，放宽后返回文字。"""
    panel = workspace._settings_panel
    row = panel.review.decisions
    controls = (row.action, row.encoding, row.focus_file, row.compare)
    for first, second in zip(controls, controls[1:]):
        assert first.geometry().right() < second.x()
    assert row.compare.geometry().right() < row.width()
    assert not row.compare.text()
    assert row.compare.accessibleName() == workspace._tr("compare", "preview")
    assert panel._keep_label.width() >= panel._keep_label.sizeHint().width()
    workspace.resize(1120, 610)
    QCoreApplication.processEvents()
    assert row.compare.text() == row.compare.accessibleName()


def test_icon_controls_have_names_and_visible_graphics(workspace):
    """每个图标操作都具备同语言的提示文字。"""
    tree = workspace._tree_panel
    panel = workspace._settings_panel
    controls = [tree.filter, tree.select_all, tree.clear_all, panel.recheck,
                panel.review.decisions.focus_file, panel.review.decisions.compare]
    for button in controls:
        assert not button.icon().isNull()
        assert button.toolTip() and button.toolTip() == button.accessibleName()


def test_log_and_table_share_the_same_available_height(workspace):
    """切换日志只换内容，返回时保持过滤，检查更新后自动回到清单。"""
    panel = workspace._settings_panel
    panel.review.files.search.setText("app")
    original = panel.pages.height()
    panel._log_toggle.click()
    QCoreApplication.processEvents()
    assert panel._log_view.isVisible() and not panel.review.isVisible()
    assert panel.title() == workspace._tr("settings", "log_title")
    assert panel.pages.height() == original
    panel._log_toggle.click()
    assert panel.review.isVisible() and panel.review.files.search.text() == "app"
    panel._log_toggle.click()
    workspace._review.show(workspace._review.report, False)
    assert panel.review.isVisible() and not panel._log_toggle.isChecked()
    assert panel.title() == workspace._tr("review", "title")
    assert panel._log_view.toPlainText()
