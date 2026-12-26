"""PureCode 的真实 Qt 控件与语言包测试环境，不读写用户配置。"""

from pathlib import Path
from unittest.mock import Mock

import pytest
from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtWidgets import QApplication

import ui.uikit_bootstrap
from core.i18n.loader import load_catalog
from core.interfaces import PluginServices
from utils.i_logger import ILogger

from pure_code.service import PureCodeService
from pure_code.ui import main_widget

PLUGIN_DIR = Path(__file__).resolve().parents[2] / "pure-code"


@pytest.fixture(scope="session")
def qt_app():
    """复用进程中的 QApplication，以原生窗口平台运行。"""
    return QApplication.instance() or QApplication([])


@pytest.fixture
def translator():
    """读取插件 XML，缺少键或格式化参数直接使测试失败。"""
    def from_language(language):
        catalog = load_catalog(PLUGIN_DIR / "text" / f"{language}.xml")
        assert catalog is not None

        def translate(group, key, **params):
            assert catalog.has(group, key), (language, group, key)
            return catalog.get(group, key).format(**params)

        return translate

    return from_language


@pytest.fixture
def widget(qt_app, monkeypatch, translator):
    """创建真实主控件，只隔离宿主任务系统、语言切换信号和业务入口。"""
    monkeypatch.setattr(main_widget, "get_language_manager", Mock())
    services = PluginServices(
        llm_facade=None, data_provider=None, task_manager=Mock(),
        logger=Mock(spec=ILogger), localization=Mock(tr=translator("zh")))
    view = main_widget.PureCodeMainWidget(services, Mock(spec=PureCodeService), "pure-test")
    yield view
    view.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
