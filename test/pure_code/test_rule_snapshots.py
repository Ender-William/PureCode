"""真实私有存储下的规则同步、导出一致性与存储故障恢复。"""

from pathlib import Path
from unittest.mock import Mock, patch

import pytest
from docx import Document

from core.data import DataProvider
from core.data.data_provider import DataProviderError
from core.interfaces import DataNamespace
from utils.i_logger import ILogger

from pure_code.function.rule_store import USER_OVERRIDES_KEY, RuleStorageError, RuleStore
from pure_code.service import PureCodeService
from pure_code.ui.language_dialog import LanguageDialog, Message

PLUGIN_DIR = Path(__file__).resolve().parents[2] / "pure-code"
PLUGIN_ID = "snapshot-test"
CUSTOM = {"name": "Sample", "extensions": ["demo"], "line_comments": ["!"]}
PYTHON = {"name": "Python", "extensions": [".py"], "line_comments": ["##"]}


@pytest.fixture
def provider(tmp_path, monkeypatch):
    """使用独立 SQLite 数据库，结束后关闭连接并恢复原单例。"""
    monkeypatch.setattr(DataProvider, "_instance", None)
    data = DataProvider(data_dir=str(tmp_path / "db"))
    yield data
    data.close()


@pytest.fixture
def editor(provider):
    """模拟 UI 实例的规则存储。"""
    return RuleStore(PLUGIN_DIR, provider, PLUGIN_ID, Mock(spec=ILogger))


@pytest.fixture
def api(provider, monkeypatch):
    """单独创建 API 实例，隔离其框架日志。"""
    monkeypatch.setattr("pure_code.service.LoggerManager", lambda: Mock(spec=ILogger))
    return PureCodeService(PLUGIN_ID, provider)


def _lookup(service):
    """按名称读取 API 的当前结果。"""
    return {rule["name"]: rule for rule in service.list_supported_languages()}


def test_two_live_instances_observe_all_edits(api, editor, provider):
    """API 在 UI 创建之前就已注册，应同步观察后续增改、恢复、删除。"""
    baseline = _lookup(api)
    assert editor.save_user_rule(CUSTOM) == []
    assert _lookup(api)["Sample"]["builtin"] is False
    assert editor.save_user_rule(PYTHON) == []
    assert _lookup(api)["Python"]["line_comments"] == ["##"]
    assert _lookup(api)["Python"]["builtin"] is True
    assert editor.restore_builtin("Python")
    assert _lookup(api)["Python"] == baseline["Python"]
    assert editor.delete_language("Sample")
    assert _lookup(api) == baseline
    assert provider.get_plugin_data(PLUGIN_ID, USER_OVERRIDES_KEY, DataNamespace.PRIVATE) == []
    assert provider.get_plugin_data(PLUGIN_ID, USER_OVERRIDES_KEY, DataNamespace.PUBLIC) is None


def test_later_edit_reads_other_instances_changes(api, editor):
    """另一个已初始化的存储编辑不同语言时，应保留已保存的前一项。"""
    assert api.get_rule_store().save_user_rule(PYTHON) == []
    assert editor.save_user_rule(CUSTOM) == []
    assert editor.is_overridden("Python")
    assert api.get_rule_store().is_overridden("Sample")
    assert editor.rule_for_extension("PY")["line_comments"] == ["##"]


def test_results_do_not_leak_nested_mutations(api, editor):
    """API 结果的嵌套列表与内置、用户规则隔离。"""
    editor.save_user_rule(CUSTOM)
    initial = _lookup(api)
    mutable = _lookup(api)
    mutable["C"]["block_comments"][0].clear()
    mutable["Sample"]["line_comments"].append("extra")
    assert _lookup(api) == initial
    local = RuleStore(PLUGIN_DIR)
    local.save_user_rule(CUSTOM)
    local.rule_for_extension("demo")["extensions"].clear()
    assert local.rule_for_extension("demo") is not None


def test_duplicate_extensions_keep_first_match(editor):
    """重叠扩展名的匹配优先级与原来的顺序查找一致。"""
    editor.save_user_rule({**CUSTOM, "extensions": ["pY", "DEMO"]})
    snapshot = editor.snapshot()
    assert snapshot.rule_for_extension("PY")["name"] == "Python"
    assert snapshot.rule_for_extension(".Demo")["name"] == "Sample"
    assert snapshot.rule_for_extension("unknown") is None


def test_export_uses_one_read_per_batch(api, editor, provider, tmp_path):
    """文件数增加不增加私有数据读取次数，输出真实 docx 验证规则命中。"""
    root = tmp_path / "code"
    root.mkdir()
    for index in range(12):
        (root / f"{index}.DEMO").write_text(f"value{index} ! omit", encoding="utf-8")
    editor.save_user_rule(CUSTOM)
    path = tmp_path / "output.docx"
    with patch.object(provider, "get_plugin_data", wraps=provider.get_plugin_data) as read:
        result = api.export_code_document(str(root), str(path))
        read.assert_called_once_with(PLUGIN_ID, USER_OVERRIDES_KEY, DataNamespace.PRIVATE, default=[])
    assert result == {"output_path": str(path), "file_count": 12, "skipped": [], "unmatched": []}
    text = "\n".join(item.text for item in Document(path).paragraphs)
    assert "value11" in text and "omit" not in text


def test_edit_during_export_affects_next_batch_only(api, editor, tmp_path):
    """第一次进度回调中更新规则，当前文档仍全部使用原规则。"""
    files = ["first.demo", "last.demo"]
    for name in files:
        (tmp_path / name).write_text("code ! marker", encoding="utf-8")
    editor.save_user_rule(CUSTOM)
    first, second = tmp_path / "first.docx", tmp_path / "second.docx"

    def edit(current, done, total):
        if current == files[0]:
            editor.save_user_rule({**CUSTOM, "line_comments": ["//"]})

    api.run_export(tmp_path, files, first, progress=edit)
    api.run_export(tmp_path, files, second)
    assert not any("marker" in p.text for p in Document(first).paragraphs)
    assert sum("marker" in p.text for p in Document(second).paragraphs) == len(files)


def test_read_failure_never_overwrites_saved_rules(editor, api, provider, tmp_path):
    """瞬时读失败不允许按空状态保存，也不能静默使用内置规则生成文档。"""
    editor.save_user_rule(CUSTOM)
    target = tmp_path / "missing.docx"
    with patch.object(provider, "get_plugin_data", side_effect=DataProviderError("busy")):
        with patch.object(provider, "set_plugin_data") as write:
            with pytest.raises(RuleStorageError):
                editor.save_user_rule(PYTHON)
            write.assert_not_called()
        with pytest.raises(RuleStorageError):
            api.list_supported_languages()
        with pytest.raises(RuleStorageError):
            api.run_export(tmp_path, [], target)
    assert not target.exists()
    assert editor.is_overridden("Sample")
    assert not editor.is_overridden("Python")
    assert "Sample" in _lookup(api)


@pytest.mark.parametrize("action", ["save", "delete", "restore"])
def test_write_failure_preserves_last_saved_state(editor, api, provider, action):
    """新增、删除和恢复写入失败均抛出可处理的错误，重试前两实例结果一致。"""
    editor.save_user_rule(CUSTOM)
    editor.save_user_rule(PYTHON)
    before = api.list_supported_languages()
    operations = {
        "save": lambda: editor.save_user_rule({**CUSTOM, "line_comments": ["?"]}),
        "delete": lambda: editor.delete_language("Sample"),
        "restore": lambda: editor.restore_builtin("Python"),
    }
    with patch.object(provider, "set_plugin_data", side_effect=DataProviderError("disk full")):
        with pytest.raises(RuleStorageError):
            operations[action]()
    assert before == editor.effective_rules() == api.list_supported_languages()
    editor._logger.error.assert_called_once()
    operations[action]()
    assert before != api.list_supported_languages()


def test_malformed_private_container_stays_intact(editor, provider):
    """私有键的容器损坏时不能按空列表覆盖。"""
    malformed = {"bad": True}
    provider.set_plugin_data(PLUGIN_ID, USER_OVERRIDES_KEY, malformed)
    with pytest.raises(RuleStorageError):
        editor.save_user_rule(CUSTOM)
    assert provider.get_plugin_data(PLUGIN_ID, USER_OVERRIDES_KEY) == malformed


def test_dialog_reads_once_for_list_and_selection(editor, provider, widget):
    """规则标签和逐行选择读取同一快照，切换表单不发起额外查询。"""
    editor.save_user_rule(PYTHON)
    with patch.object(provider, "get_plugin_data", wraps=provider.get_plugin_data) as read:
        dialog = LanguageDialog(widget._tr, editor, widget)
        for row in range(dialog._list.count()):
            dialog._list.setCurrentRow(row)
        assert dialog._list.item(0).text().endswith(widget._tr("language", "tag_overridden"))
        assert read.call_count == 1


def test_failed_save_keeps_editor_for_retry(editor, provider, widget):
    """保存失败保留输入、显示错误并允许点击同一按钮重试。"""
    dialog = LanguageDialog(widget._tr, editor, widget)
    dialog._on_add()
    dialog._name_edit.setText(" Sample ")
    dialog._extensions_edit.setText(".demo")
    dialog._line_edit.setText("!")
    with patch.object(Message, "success") as saved, patch.object(Message, "error") as error:
        with patch.object(provider, "set_plugin_data", side_effect=DataProviderError("full")):
            dialog._save_button.click()
        saved.assert_not_called()
        error.assert_called_once_with(dialog, widget._tr("language", "storage_error"))
        assert dialog._name_edit.text().strip() == "Sample"
        assert dialog._save_button.isEnabled()
        dialog._save_button.click()
        saved.assert_called_once()
    assert dialog._selected_name() == "Sample"
    assert not dialog._restore_button.isEnabled()


def test_missing_service_explains_memory_only(widget):
    """无数据服务时明确提示变更范围，避免误报已持久化。"""
    store = RuleStore(PLUGIN_DIR)
    dialog = LanguageDialog(widget._tr, store, widget)
    with patch.object(Message, "warning") as warning, patch.object(Message, "success") as saved:
        dialog._save_rule(CUSTOM)
        warning.assert_called_once_with(dialog, widget._tr("language", "memory_only"))
        saved.assert_not_called()
    assert store.is_overridden("Sample")


def test_registration_failure_can_recover(provider):
    """已配置的存储临时注册失败时阻止保存，恢复后仍能注册并持久化。"""
    with patch.object(provider, "register_plugin", side_effect=DataProviderError("busy")):
        store = RuleStore(PLUGIN_DIR, provider, PLUGIN_ID)
        assert not store.memory_only
        with pytest.raises(RuleStorageError):
            store.save_user_rule(CUSTOM)
    assert store.save_user_rule(CUSTOM) == []
    assert RuleStore(PLUGIN_DIR, provider, PLUGIN_ID).is_overridden("Sample")


def test_dialog_open_reports_unreadable_storage(editor, provider, widget):
    """打开对话框读取出错时给出提示，不能以空白规则列表继续编辑。"""
    widget._service.get_rule_store.return_value = editor
    with patch.object(Message, "error") as error, patch.object(LanguageDialog, "exec") as show:
        with patch.object(provider, "get_plugin_data", side_effect=DataProviderError("busy")):
            widget._open_language_dialog()
            show.assert_not_called()
        error.assert_called_once_with(widget, widget._tr("language", "storage_error"))
        widget._open_language_dialog()
        show.assert_called_once()


@pytest.mark.parametrize("action", ["delete", "restore"])
def test_dialog_does_not_hide_failed_removal(editor, provider, widget, action):
    """删除和恢复写入失败时，保留选中状态及原值，不能误报恢复成功。"""
    rule = CUSTOM if action == "delete" else PYTHON
    editor.save_user_rule(rule)
    dialog = LanguageDialog(widget._tr, editor, widget)
    dialog._reload_list(rule["name"])
    with patch.object(Message, "success") as saved, patch.object(Message, "error") as error:
        with patch.object(provider, "set_plugin_data", side_effect=DataProviderError("busy")):
            if action == "delete":
                dialog._delete_rule(rule["name"], True)
            else:
                dialog._restore_button.click()
        saved.assert_not_called()
        error.assert_called_once()
    assert dialog._selected_name() == rule["name"]
    assert editor.is_overridden(rule["name"])
