"""项目方案的私有存储、变更比较、隐私和错误恢复。"""

import json
from unittest.mock import Mock, patch

import pytest

from core.data import DataProvider
from core.data.data_provider import DataProviderError
from core.interfaces import DataNamespace

from pure_code.function.manifest import Action, Choice, ReviewOptions
from pure_code.function.project_plan import LAST_SESSION, ProjectChanges, ProjectPlan
from pure_code.function.project_store import ProjectStorageError, project_key
from pure_code.service import PureCodeService

PLUGIN = "pure-code-project-test"


@pytest.fixture
def api(tmp_path, monkeypatch):
    """真实 SQLite，关闭连接并恢复宿主单例。"""
    monkeypatch.setattr(DataProvider, "_instance", None)
    monkeypatch.setattr("pure_code.service.LoggerManager", Mock)
    db = DataProvider(data_dir=str(tmp_path / "db"))
    try:
        yield PureCodeService(PLUGIN, db), db
    finally:
        db.close()


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    (root / "one.py").write_bytes(b"answer = 42")
    (root / "two.py").write_bytes(b"second = 0")
    (root / ".env").write_bytes(b"secret-demo")
    return root


def _plan(service, project):
    scan = service.scan_project(project)
    options = ReviewOptions(False, True, {"one.py": Choice(Action.ORIGINAL),
                                          ".env": Choice(Action.INCLUDE), "two.py": Choice(Action.EXCLUDE)})
    return ProjectPlan(scan.stamps, (".py", ""), tuple(scan.files), ("two.py", "one.py"), options,
                       "D:/exports/print.docx", {"software": "Demo"}, ("build",))


def test_persist_and_forget(api, project):
    """重建服务能读回项目，其他 UUID 不可见，删除方案与遗忘项目互不干扰。"""
    service, db = api
    service.projects.save(project, _plan(service, project))
    service.projects.save(project, _plan(service, project), "release")
    restored = PureCodeService(PLUGIN, db).projects
    assert restored.last_path() == str(project)
    plan = restored.load(str(project).upper())[LAST_SESSION]
    assert plan.order == ("two.py", "one.py") and plan.extensions == (".py", "")
    assert plan.options.remove_blank_lines and not plan.options.keep_unmatched
    assert ".env" not in plan.options.choices and plan.options.choices["one.py"].action == Action.ORIGINAL
    assert plan.output.endswith(".docx") and plan.document == {"software": "Demo"}
    assert PureCodeService("another", db).projects.load(project) == {}
    assert not db.get_all_plugin_data(PLUGIN, DataNamespace.PUBLIC)
    restored.remove(project, "release")
    assert list(restored.load(project)) == [LAST_SESSION]
    restored.forget(project)
    assert restored.load(project) == {} and not restored.last_path()


def test_changes_and_confirmation(api, project):
    """变动记录按相对路径比较，新增默认不勾选、失效例外不恢复。"""
    service, _ = api
    plan = _plan(service, project)
    (project / "two.py").unlink()
    (project / "one.py").write_bytes(b"other = 42 + 2")
    (project / "new.C").write_bytes(b"int main() {}")
    scan = service.scan_project(project)
    changes = ProjectChanges.compare(plan, scan.stamps)
    assert changes.added == ("new.C",) and changes.missing == ("two.py",)
    assert changes.changed == ("one.py",) and changes.order == ("one.py",)
    assert "one.py" not in changes.choices
    for consent in (False, True):
        restored = changes.restore(plan, set(scan.extension_counts), consent)
        assert ("new.C" in restored.checked) == consent
        assert (".c" in restored.extensions) == consent
        assert "two.py" not in restored.checked


def test_no_body_in_project_storage(api, project):
    """存储不写入源码、配置正文或本机 UUID 之外的目录文件。"""
    service, db = api
    service.projects.save(project, _plan(service, project))
    raw = json.dumps(db.get_all_plugin_data(PLUGIN), ensure_ascii=False)
    assert "answer = 42" not in raw and "secret-demo" not in raw
    assert sorted(p.name for p in project.iterdir()) == [".env", "one.py", "two.py"]


def test_corrupt_cannot_autosave_over_prior_data(api, project):
    """版本不支持时不以空白项目覆盖，明确遗忘后可重用。"""
    service, db = api
    key = project_key(project)
    invalid = {"schema": 99, "plans": {"draft": None}}
    db.set_plugin_data(PLUGIN, key, invalid, notify=False)
    with pytest.raises(ProjectStorageError):
        service.projects.save(project, _plan(service, project))
    assert db.get_plugin_data(PLUGIN, key) == invalid
    service.projects.forget(project)
    service.projects.save(project, _plan(service, project))
    assert service.projects.load(project)


@pytest.mark.parametrize("unsafe", ["../foo", "C:/external.py", "/outside", "file:stream", "x\\y"])
def test_untrusted_relative_paths(api, project, unsafe):
    """手工改动过的记录不能扩大扫描输入。"""
    service, db = api
    raw = _plan(service, project).dump()
    raw["checked"] = [unsafe]
    db.set_plugin_data(PLUGIN, project_key(project), {"schema": 1, "plans": {"bad": raw}})
    with pytest.raises(ProjectStorageError):
        service.projects.load(project)


def test_save_failure_preserves_others(api, project):
    """写入失败不修改已有方案，移除记录不会清除其他项目或私有语言规则。"""
    service, db = api
    plan = _plan(service, project)
    service.projects.save(project, plan, "saved")
    service.projects.save(project.parent, plan, "other")
    service.get_rule_store().save_user_rule({"name": "DSL", "extensions": ["dsl"], "line_comments": ["!"]})
    with patch.object(db, "set_plugin_data", side_effect=DataProviderError("full")):
        with pytest.raises(ProjectStorageError):
            service.projects.save(project, plan, "new")
    assert list(service.projects.load(project)) == ["saved"]
    service.projects.forget(project)
    assert service.projects.load(project.parent) and service.get_rule_store().is_overridden("DSL")
