"""内存 MCP 会话直接使用宿主工具定义、桥接和分发，不开放端口或访问实际注册表。"""

import asyncio
import json
from functools import partial
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from docx import Document
from mcp.shared.memory import create_connected_server_and_client_session

from core.mcp.bridge import MCPBridge
from core.mcp.server import MCPHostServer
from core.plugin.manager import PluginManager
from pure_code.information import PureCodePluginInfo
from pure_code.service import PureCodeService

PLUGIN_ID = "pure-test"
EXPORT = PLUGIN_ID + "__export_code_document"
LANGUAGES = PLUGIN_ID + "__list_supported_languages"


@pytest.fixture
def server(monkeypatch):
    """仅替换 PluginManager 的注册表数据，真实构造接口参数和调用方法。"""
    monkeypatch.setattr("pure_code.service.LoggerManager", Mock)
    service = PureCodeService()
    metadata = PureCodePluginInfo().service_api
    record = SimpleNamespace(api_descriptions=metadata, plugin_name="PureCode",
                             api_methods={name: getattr(service, name) for name in metadata})
    pm = SimpleNamespace(_api_registry={PLUGIN_ID: record}, _logger=Mock())
    pm.get_all_function_tools = partial(PluginManager.get_all_function_tools, pm)
    pm.call_plugin_method = partial(PluginManager.call_plugin_method, pm)
    monkeypatch.setattr("core.mcp.bridge.get_plugin_manager", lambda: pm)
    monkeypatch.setattr("core.mcp.server.PluginManager", lambda: pm)
    host = MCPHostServer()
    config = SimpleNamespace(exposed_plugins=[PLUGIN_ID])
    MCPBridge(SimpleNamespace(get_server=lambda: host, get_server_config=lambda: config)).sync_plugin_api_to_mcp_server()
    return host


def test_mcp_preflight_and_save(server, tmp_path):
    """核对可选参数、保留默认值、无正文检查、按校验值导出和旧确认拦截。"""
    root = tmp_path / "demo"
    root.mkdir()
    (root / "a.py").write_bytes(b"value=42 # review\n\nprint(value)")
    (root / "b.sql").write_bytes(b"SELECT 1; -- note")
    assert set(server.registered_tools) == {EXPORT, LANGUAGES}
    asyncio.run(_exercise(server, root, tmp_path / "code.docx"))


async def _exercise(server, root, target):
    """会话只使用本地内存流。"""
    async with create_connected_server_and_client_session(server._fastmcp) as client:
        tools = {tool.name: tool for tool in (await client.list_tools()).tools}
        assert set(tools[EXPORT].inputSchema["required"]) == {"project_dir", "output_path"}
        result = await client.call_tool(LANGUAGES, {})
        assert not result.isError and "Kotlin" in str(result.content)
        params = {"project_dir": str(root), "output_path": str(target),
                  "options": {"file_order": ["b.sql"], "document": {"software": "Sample"}}}
        check = await client.call_tool(EXPORT, {**params, "output_path": "", "preflight_only": True})
        assert not check.isError and not target.exists()
        report = json.loads(check.content[0].text)
        assert report["included"] == 2 and "value=42" not in str(check.content)
        await _deliver(client, target, root, {**params, "revision": report["revision"]})


async def _deliver(client, target, root, params):
    saved = await client.call_tool(EXPORT, params)
    assert not saved.isError
    assert [p.text for p in Document(target).paragraphs] == [
        "Sample", "b.sql", "SELECT 1;", "a.py", "value=42", "", "print(value)"]
    before = target.read_bytes()
    (root / "b.sql").write_bytes(b"SELECT 2;")
    rejected = await client.call_tool(EXPORT, params)
    assert rejected.isError and target.read_bytes() == before
