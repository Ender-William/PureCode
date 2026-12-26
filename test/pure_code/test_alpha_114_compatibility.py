"""交叉核对安装器、框架版本声明、插件入口与服务契约。"""

import inspect
import json
from pathlib import Path

from core.plugin.framework_compatibility import evaluate_framework_compatibility
from core.plugin.package_discovery import inspect_package
from core.plugin.plugin_version import PluginVersion

from pure_code.information import PureCodePluginInfo
from pure_code.service import PureCodeService

REPO = Path(__file__).resolve().parents[2]
PLUGIN = REPO / "pure-code"
TARGET = "alpha.1.1.4"


def test_installer_recognizes_verified_version():
    """以实测版本精确判定，允许将来宿主升级后继续回归该声明。"""
    descriptor = json.loads((PLUGIN / "IXPlugin.json").read_text(encoding="utf-8"))
    compatibility = evaluate_framework_compatibility(descriptor, PluginVersion.from_string(TARGET))
    assert compatibility.is_verified and not compatibility.invalid_entries
    assert TARGET in compatibility.declared_versions
    inspected = inspect_package(REPO)
    matches = [item for item in inspected.candidates if item.descriptor_id == PLUGIN.name]
    assert inspected.has_index and len(matches) == 1
    item = matches[0]
    assert item.valid and item.declared_in_index and (REPO / item.rel_path / item.main).is_file()
    assert TARGET in item.framework_compatibility.declared_versions
    assert item.dependencies == descriptor["dependencies"]
    assert item.version == PureCodePluginInfo().version.to_string()
    assert item.descriptor_id == PureCodePluginInfo().plugin_type_id


def test_public_service_contract_matches_metadata():
    """两个公开入口的参数名、必填性和默认值与插件声明一致。"""
    api = PureCodePluginInfo().service_api
    assert set(api) == {"list_supported_languages", "export_code_document"}
    for method, schema in api.items():
        signature = inspect.signature(getattr(PureCodeService, method))
        params = schema["parameters"]
        assert list(signature.parameters) == ["self", *params]
        for name, param in params.items():
            default = signature.parameters[name].default
            assert (default is inspect.Parameter.empty) == param["required"]
            if not param["required"]:
                assert default == param["default"]
