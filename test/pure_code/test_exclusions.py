"""排除规则在扫描剪枝、内存筛选、项目恢复中的边界一致。"""

import pytest

from pure_code.function.exclusions import PATTERN_LENGTH, PATTERN_LIMIT, Exclusions, normalize_patterns
from pure_code.function.manifest import ReviewOptions
from pure_code.function.project_plan import ProjectChanges, ProjectPlan
from pure_code.function.project_scanner import ProjectScanner


@pytest.mark.parametrize("pattern,path,excluded", [
    ("vendor/", "lib/VENDOR/child.py", True), ("vendor/", "lib/vendor", False),
    ("vendor", "lib/vendor", True), ("vendor/", "vendor2/mod.js", False),
    ("*.MIN.JS", "assets/css/a.min.js", True), ("*.js", "a.ts", False),
    ("src/*.py", "src/app.py", True), ("src/*.py", "src/sub/app.py", False),
    ("src/*.py", "lib/src/app.py", False), (r"src\**\*.py", "SRC/app.py", True),
    ("src/**/view?.py", "src/内层/目录/view2.py", True), ("src/**/view?.py", "src/view24.py", False),
    ("src/**", "src", False), ("src/**", "lib/src/a.py", False),
    ("**/cache/", ".config/cache/sub/data", True), ("src/**/generated/", "src/generated/x.py", True),
    ("**/a/**/b/*.ts", "a/a/a/b/x.ts", True), ("**", "anything", True),
    ("[ab].py", "src/A.py", True), ("[!a].py", "a.py", False),
])
def test_match(pattern, path, excluded):
    """无路径片段的规则作用于任意层，带路径的模式从项目根匹配。"""
    assert Exclusions([pattern]).matches(path) is excluded


@pytest.mark.parametrize("value", [
    "pattern", None, [False], [1], ["!keep"], ["../x"], ["src/./child"], ["src//file"], ["."],
    ["/root"], [r"C:\temp"], [r"\\host\file"], ["foo:stream"], ["x\0y"], ["x\nz"], ["a**b"],
    ["p" * (PATTERN_LENGTH + 1)], ["x"] * (PATTERN_LIMIT + 1),
])
def test_invalid_patterns(value):
    """不接受路径越界、非法模式或超限输入。"""
    with pytest.raises(ValueError):
        Exclusions(value)


def test_deduplicate_and_count():
    """忽略空行和大小写重复，按扩展名统计排除量。"""
    patterns = normalize_patterns([" \t", " Vendor/ ", "vendor/", "./*.MAP", "*.map"])
    assert patterns == ("Vendor/", "*.MAP")
    counts = Exclusions(patterns).excluded_counts(["src/a.py", "vendor/b.PY", "vendor/noext", "bundle.map"])
    assert counts == {".py": 1, "": 1, ".map": 1}


def test_prune_before_visiting_and_match_cached_scan(tmp_path, monkeypatch):
    """剪枝路径不取文件元信息，与 UI 在完整索引上重新筛选的结果一致。"""
    for name in ("third/vendor/a.py", "lib/y.js", "src/app.py", "src/test.g.py", "src/g/x.g.py"):
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
    scanner = ProjectScanner()
    all_files = scanner.scan(tmp_path)
    visited = []
    monkeypatch.setattr(scanner, "_stamp", lambda file: visited.append(file.name) or "stamp")
    patterns = ("vendor/", "src/**/*.g.py")
    selected = scanner.scan(tmp_path, exclude_patterns=patterns, track_changes=True)
    assert visited == ["y.js", "app.py"]
    assert Exclusions(patterns).remaining(all_files.files) == selected.files == ["lib/y.js", "src/app.py"]
    assert selected.extension_counts == {".js": 1, ".py": 1} and list(selected.stamps) == selected.files


def test_excluded_paths_do_not_affect_project_changes():
    """排除范围内的增删改均不触发恢复请求，主动选入新增文件也不会使它们回流。"""
    old = {"app.py": "1", "vendor/old.py": "1", "vendor/changed.py": "before"}
    plan = ProjectPlan(old, (".py",), tuple(old), tuple(old), ReviewOptions(), patterns=("vendor/",))
    new = {"app.py": "1", "new.py": "2", "vendor/added.py": "1", "vendor/changed.py": "after"}
    delta = ProjectChanges.compare(ProjectPlan.parse(plan.dump()), new)
    assert delta.added == ("new.py",) and not delta.missing and not delta.changed
    restored = delta.restore(plan, {".py"}, True)
    assert restored.checked == ("app.py", "new.py") and restored.order == ("app.py",)
    assert restored.patterns == plan.patterns
