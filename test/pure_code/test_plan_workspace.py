"""在真实 SQLite 中保存一份选择，再通过新窗口恢复，验证清除与重试边界。"""

from unittest.mock import Mock, patch

import pytest
from PySide6.QtCore import QCoreApplication, QEvent, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QDialog

from core.data import DataProvider
from core.data.data_provider import DataProviderError
from core.interfaces import PluginServices

from pure_code.function.manifest import Action, Choice
from pure_code.function.project_plan import LAST_SESSION
from pure_code.service import PureCodeService
from pure_code.ui.main_widget import Message, PureCodeMainWidget
from pure_code.ui.plan_dialog import PlanDialog
from pure_code.ui.project_memory import SAVE_DELAY_MS

PLUGIN = "memory-test"


@pytest.fixture
def views(tmp_path, qt_app, monkeypatch, translator):
    """分别构造新服务和主窗口，模拟卸载后重开。"""
    monkeypatch.setattr(DataProvider, "_instance", None)
    monkeypatch.setattr("pure_code.service.LoggerManager", Mock)
    monkeypatch.setattr("pure_code.ui.main_widget.get_language_manager", Mock())
    db = DataProvider(data_dir=str(tmp_path / "db"))
    opened = []
    services = PluginServices(None, db, None, Mock(), localization=Mock(tr=translator("zh")))

    def create():
        view = PureCodeMainWidget(services, PureCodeService(PLUGIN, db), PLUGIN)
        opened.append(view)
        return view

    yield create
    for view in opened:
        view.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    db.close()


@pytest.fixture
def view(views, tmp_path):
    """打开两种语言的真实目录，保留一个未勾选文件。"""
    root = tmp_path / "demo"
    root.mkdir()
    for file in ("a.py", "b.py", "c.js"):
        (root / file).write_bytes(b"x = 42")
    current = views()
    scan = current._service.scan_project(root)
    current._load_project(scan, {".py", ".js"})
    current._tree_panel._paths["a.py"].setCheckState(0, Qt.CheckState.Unchecked)
    current._custom_order = ["c.js", "b.py"]
    current._settings_panel._blank_switch.click()
    current._review.choices["b.py"] = Choice(Action.ORIGINAL)
    current._memory.output_saved(str(tmp_path / "last.docx"))
    return current


def test_resume_and_changed_files(view, views, tmp_path):
    """重开后新增文件默认不勾选，保留手工顺序、命名方案和输出路径。"""
    root = view._project_root
    (tmp_path / "demo" / "add.py").write_bytes(b"x=7")
    view.flush_project()
    reopened = views()
    assert reopened._memory.last == root and not reopened._welcome.resume.isHidden()
    with patch.object(PlanDialog, "exec", return_value=QDialog.DialogCode.Accepted):
        reopened._welcome.resume.click()
    assert reopened._ordered_checked_files() == ["c.js", "b.py"]
    assert reopened._review.choices == {"b.py": Choice(Action.ORIGINAL)}
    assert not reopened._settings_panel.is_remove_blank_lines()
    assert reopened._memory.output.endswith("last.docx")
    assert reopened._tree_panel._paths["add.py"].checkState(0) == Qt.CheckState.Unchecked


@pytest.mark.parametrize("include", [False, True])
def test_explicit_new_type(view, tmp_path, include):
    """确认新增时可连同未出现过的扩展名一起选入。"""
    (tmp_path / "demo" / "new.rs").touch()
    scan = view._service.scan_project(view._project_root)
    dialog = PlanDialog(view._tr, scan, view._service.projects.load(scan.root), view)
    dialog._new.setChecked(include)
    restored = dialog.restored()
    assert ("new.rs" in restored.checked) == include
    assert (".rs" in restored.extensions) == include


def test_named_plan_and_forget_pause(view):
    """命名方案独立，明确忘记后即使后续勾选也不自动重建。"""
    store = view._service.projects
    root = view._project_root
    dialog = PlanDialog(view._tr, view._scan, store.load(root), view, manage=True)
    with patch.object(Message, "success"), patch.object(Message, "info"):
        view._memory._save_named(dialog, "Test")
        assert set(store.load(root)) == {LAST_SESSION, "Test"}
        view._memory._remove(dialog, "Test")
        assert list(store.load(root)) == [LAST_SESSION]
        view._memory._forget(dialog)
    view._tree_panel.select_all.click()
    view.flush_project()
    assert not store.load(root) and not store.last_path()


def test_automatic_selection_write_and_storage_failure(view):
    """计时合并生效，失败后旧记录仍在，界面仍可操作。"""
    root = view._project_root
    store = view._service.projects
    view._tree_panel.select_all.click()
    QTest.qWait(SAVE_DELAY_MS * 2)
    assert len(store.load(root)[LAST_SESSION].checked) == 3
    view._tree_panel.clear_all.click()
    with patch.object(Message, "warning") as warn:
        with patch.object(view._services.data_provider, "set_plugin_data", side_effect=DataProviderError("full")):
            view.flush_project()
    warn.assert_called_once()
    assert len(store.load(root)[LAST_SESSION].checked) == 3
    assert view._tree_panel.checked_count() == 0
