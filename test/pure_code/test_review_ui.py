"""UIKit 检查清单、类型预设、项目导航的真实控件测试。"""

from PySide6.QtGui import QAction

from pure_code.function.manifest import Action, Choice, Entry, Manifest
from pure_code.function.source_reader import Issue, Source
from pure_code.ui.file_type_dialog import FileTypeDialog
from pure_code.ui.overview import ProjectHeader, Welcome
from pure_code.ui.review_panel import ACTIONS, ENCODINGS, ReviewPanel
from pure_code.ui.review_table import PAGE_SIZE


def _report():
    """仅最后一项为配置，覆盖分页和待复核过滤。"""
    clean = [Entry(f"src/{i}.py", "Python", Source("x = 1", "utf-8"), "x = 1", (), True, Choice())
             for i in range(PAGE_SIZE)]
    config = Entry("local.config", "", Source("demo"), "demo", (Issue.PRIVATE,), False, Choice())
    return Manifest(tuple([*clean, config]), "rules")


def test_type_preset_and_empty_protection(widget):
    """已识别预设与零项禁止确认。"""
    types = FileTypeDialog(widget._tr, {".py": 2, "": 1}, widget, recognized={".py", ".rb"})
    types._source_button.click()
    assert types.selected_extensions() == {".py"}
    types._boxes[".py"].click()
    assert not types.ok_button().isEnabled()
    types.select({""})
    assert types.ok_button().isEnabled() and types.selected_extensions() == {""}


def test_review_filter_and_overrides(widget, translator):
    """文件处理、定位与翻译互不干扰，预览失效后释放正文。"""
    panel = ReviewPanel(widget._tr, widget)
    panel.retranslate()
    panel.display(_report())
    assert panel.files.table.rowCount() == PAGE_SIZE
    assert panel.decisions._entry.path == "src/0.py"
    panel.files.pager.set_current(2)
    assert panel.decisions._entry.path == "local.config"
    panel.files.mode.set_current(1)
    assert panel.files.table.rowCount() == 1
    widget._i18n.tr = translator("en")
    panel.retranslate()
    assert panel.files.mode.current() == 1
    assert "Potential secrets" in panel.decisions.path.toolTip()
    _check_decisions(panel.decisions)
    panel.files.search.setText("missing")
    assert panel.decisions._entry is None
    panel.display(None)
    assert not panel.files._all and panel.decisions._entry is None


def _check_decisions(decisions):
    """信号仅在用户操作时发出，组合编码与处理选择。"""
    picked, locate = [], []
    decisions.changed.connect(lambda name, value: picked.append((name, value)))
    decisions.locate.connect(locate.append)
    decisions.focus_file.click()
    decisions.encoding.setCurrentIndex(ENCODINGS.index("big5"))
    index = ACTIONS.index(Action.ORIGINAL)
    decisions.action.setCurrentIndex(index)
    decisions.action.activated.emit(index)
    assert picked == [("local.config", Choice(Action.ORIGINAL, "big5"))]
    assert locate == ["local.config"]


def test_overview_binds_actions(widget):
    """打开按钮使用同一动作，路径标签保留完整提示。"""
    actions = {key: QAction(widget) for key in ("select_dir", "language_settings", "start_export")}
    header = ProjectHeader(widget._tr, actions, widget)
    welcome = Welcome(widget._tr, actions["select_dir"], widget)
    welcome.retranslate()
    header.set_project(None)
    assert header.open.isHidden()
    header.set_project("C:/example/demo")
    assert not header.open.isHidden() and header._project.toolTip() == "C:/example/demo"
    actions["select_dir"].setEnabled(False)
    assert not welcome.open.isEnabled() and not header.open.isEnabled()
