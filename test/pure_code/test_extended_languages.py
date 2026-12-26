"""新增内置规则、特殊字符串、样例和既有自定义扩展的兼容性。"""

from pathlib import Path
from unittest.mock import Mock

import pytest
from docx import Document

from pure_code.function.comment_stripper import CommentStripper
from pure_code.function.comparison import example_for, try_rule
from pure_code.function.rule_store import RuleStore
from pure_code.function.source_reader import is_private
from pure_code.service import PureCodeService

PLUGIN = Path(__file__).resolve().parents[2] / "pure-code"
STORE = RuleStore(PLUGIN)
NAMES = {
    "kt": "Kotlin", "swift": "Swift", "dart": "Dart", "scala": "Scala",
    "sql": "SQL", "lua": "Lua", "sh": "Shell", "ps1": "PowerShell",
    "php": "PHP", "rb": "Ruby", "css": "CSS", "scss": "SCSS", "jsonc": "JSONC",
}


@pytest.mark.parametrize("ext,name", NAMES.items())
def test_language_example_round_trip(ext, name, tmp_path, monkeypatch):
    """每种规则均从插件配置读取，经试跑、检查直到 DOCX 正文回读。"""
    monkeypatch.setattr("pure_code.service.LoggerManager", Mock)
    service = PureCodeService()
    rule = STORE.rule_for_extension(ext.upper())
    assert rule["name"] == name and rule["builtin"]
    sample = example_for(rule)
    cleaned = try_rule(rule, sample, True)
    assert not cleaned.uncertain and "note" in sample and "note" not in cleaned.code
    source = tmp_path / f"entry.{ext}"
    source.write_text(sample, encoding="utf-8")
    assert service.scan_project(tmp_path).recognized == {f".{ext}"}
    out = tmp_path / "result.docx"
    response = service.export_code_document(str(tmp_path), str(out), [ext], True)
    assert response["file_count"] == 1 and response["unmatched"] == []
    assert "\n".join(p.text for p in Document(out).paragraphs[2:]) == cleaned.code


@pytest.mark.parametrize("ext,body,tail", [
    ("kt", 'val s = """// \\"""', "// note"),
    ("scala", "val `a//b` = 1", "/* one /* two */ three */"),
    ("swift", 'let a = ##"a "// keep "# /"##', "/* one /* two */ three */"),
    ("dart", r"const x = r'c:\dir\';", "// note"),
    ("dart", "final t = '''// one\n\n// two''';", "/* note */"),
    ("sql", "SELECT 'it''s -- ok', [name--x], $q$/* keep */$q$", "-- note"),
    ("sql", "SELECT $$first\n\n-- value$$;", "/* one /* two */ three */"),
    ("lua", "x = [==[-- keep ]=] \n\nvalue]==]", "--[=[ drop ]=]"),
    ("lua", "x = 2", "--[[ drop\nmore ]]"),
    ("ps1", "$x = @'\n# value\n\n<#data#>\n'@", "# note"),
    ("ps1", "$x = 'It''s # ok'", "<# note #>"),
    ("ps1", "Write-Output `#value", "# note"),
    ("sh", "echo a#b $#{x} ${#name} ${x#*.}", "# note"),
    ("bash", "#!/usr/bin/env bash\necho 'it\\' \\#value", "# note"),
    ("rb", "x = %q{one {# two} three}", "# note"),
    ("php", "#[Example] function get() { return '#'; }", "# note"),
    ("css", 'a::after { content: "/*"; }', "/* note */"),
    ("scss", "p { background: url(https://example.org/logo); }", "// note"),
    ("jsonc", '{"v": "https://example.org/*"}', "// note"),
])
def test_keep_literals(ext, body, tail):
    """字符串和解释器标记逐字保留，去除紧随其后的真实注释。"""
    rule = STORE.rule_for_extension(ext)
    result = CommentStripper().process(body + " " + tail + "\n", rule, True)
    assert result.code == body and not result.uncertain


@pytest.mark.parametrize("ext,raw,expected", [
    ("sh", "cat <<'END'\n# data\n\nEND\necho ok # note", "cat <<'END'\n# data\n\nEND\necho ok"),
    ("rb", "x = <<~KEY\n# data\n  KEY\nputs x # note", "x = <<~KEY\n# data\n  KEY\nputs x"),
    ("rb", "x = 1\n=begin\nstuff\n=end\ny = 2", "x = 1\ny = 2"),
    ("php", "<?php $s = <<<'TXT'\n// data\nTXT; // note", "<?php $s = <<<'TXT'\n// data\nTXT;"),
    ("php", "<?php echo 2; // note ?>", "<?php echo 2; ?>"),
    ("css", "a/**/.tag { /* ok */color: red; }", "a.tag { color: red; }"),
    ("lua", "x = 2 --[==[a\n-- inside]==]\nprint(x)", "x = 2\nprint(x)"),
])
def test_multiline_and_boundaries(ext, raw, expected):
    """不同缩进和界定符、CSS 选择器与 PHP 结束标签。"""
    result = CommentStripper().process(raw, STORE.rule_for_extension(ext), True)
    assert not result.uncertain and result.code == expected


@pytest.mark.parametrize("ext,body", [
    ("kt", '"""no end'), ("swift", '##"missing"#'), ("dart", "r'unfinished"),
    ("sql", "SELECT $block$ -- code"), ("lua", "--[=[open]]\ncall()"), ("lua", "[==[open"),
    ("php", "<?php // comment ?> <a>template</a>"), ("php", "<?php $x = <<<LABEL\ns"),
    ("rb", "%q{a#b"), ("sh", "cat <<EOF\n# value"), ("ps1", "@'\n# data\n"),
    ("scss", "url(https://example.org"), ("jsonc", '{"k": "v" /*'),
])
def test_incomplete_or_mixed_preserves_input(ext, body):
    """语法边界不清楚时保留整份输入供人工复核。"""
    result = CommentStripper().process(body, STORE.rule_for_extension(ext), True)
    assert result.uncertain and result.code == body


def test_existing_custom_extension_wins_only_over_new_builtins():
    """之前可用的扩展名不因更新失效，原始 Python 等内置规则优先级不变。"""
    rules = RuleStore(PLUGIN)
    assert not rules.save_user_rule({"name": "Private", "extensions": ["py", "kt", "sql"], "line_comments": ["!"]})
    assert rules.effective_rules()[-1]["name"] == "Private"
    assert rules.rule_for_extension("kt")["name"] == rules.rule_for_extension(".SQL")["name"] == "Private"
    assert rules.rule_for_extension("py")["name"] == "Python"
    assert rules.rule_for_extension("kts")["name"] == "Kotlin"
    assert rules.delete_language("Private") and rules.rule_for_extension("kt")["name"] == "Kotlin"


def test_override_can_disable_lua_blocks():
    """试跑表单禁用块规则后尊重修改。"""
    rule = {**STORE.rule_for_extension("lua"), "block_comments": []}
    assert try_rule(rule, "--[[ hidden\nshown\n]]", False).code == "shown\n]]"


@pytest.mark.parametrize("path", [".gitignore", "config.php", "config.xml", ".plugin_info.json", "config.jsonc"])
def test_new_config_names_require_opt_in(path):
    """识别文件语言不意味着同意把配置放入正文。"""
    assert is_private(Path(path))
