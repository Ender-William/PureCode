"""常用语言的原始字符串、分隔、正则与模板表达式。"""

from pathlib import Path

import pytest

from pure_code.function.comment_stripper import CommentStripper
from pure_code.function.rule_store import RuleStore

PLUGIN_DIR = Path(__file__).resolve().parents[2] / "pure-code"
STORE = RuleStore(PLUGIN_DIR)


@pytest.mark.parametrize("extension", ["c", "cpp", "ts", "java", "rs", "go", "cs"])
@pytest.mark.parametrize("source,expected", [
    ("int/**/count = 0;", "int count = 0;"), ("x +/**/+y", "x + +y"),
    ("a /* note */ b", "a  b"), ("a/**/;", "a;"), ("x/**//**/y", "x y"),
])
def test_required_separator(extension, source, expected):
    """只在可能粘连时为空注释保留分隔。"""
    assert CommentStripper().strip(source, STORE.rule_for_extension(extension)) == expected


@pytest.mark.parametrize("extension,code", [
    ("cpp", "auto size = 1'000;"),
    ("cpp", 'auto str = u8R"tag(text " // value )tag";'),
    ("cpp", 'auto str = R"(first\n\n/* inside */ " ok)";'),
    ("cs", 'var path = @"C:\\path\\";'),
    ("cs", 'var text = $@"first "" // value";'),
    ("cs", 'var text = """one " // two""";'),
    ("go", "s := `C:\\temp\\`"),
    ("rs", 'let text = br##"a " // keep "# /* inside */ "##;'),
    ("rs", 'let text = r"a // keep";'),
    ("java", 'var s = """\n  // string\n\n  """;'),
    ("ts", r"const pattern = /[/*]/g;"),
    ("ts", r"const url = /https?:\/\//gi;"),
    ("js", r"const escapes = /[/][\\/*]/;"),
    ("js", "const quote = `first\n\n// not a comment`;"),
    ("js", "const ratio = a / b / c;"),
    ("js", "const ratio = a++ / b;"),
])
def test_literal_and_trailing_comment(extension, code):
    """所有字面量逐字保留，末尾行注释和追加空行移除。"""
    source = code + " // drop\n\nnext(); // second\n"
    cleaned = CommentStripper().process(source, STORE.rule_for_extension(extension), True)
    assert not cleaned.uncertain and cleaned.code == code + "\nnext();"


def test_nested_template_expression_and_regex():
    """嵌套模板表达式中的代码注释移除，常量片段保持不动。"""
    source = 'const t = `// keep ${fn(`${x /*drop*/ + y}`, {rx: /[/*]/})}`; // end'
    expected = source.replace("/*drop*/", "").removesuffix(" // end")
    result = CommentStripper().process(source, STORE.rule_for_extension("js"))
    assert result.code == expected and not result.uncertain


@pytest.mark.parametrize("extension,source", [
    ("cpp", 'x = R"x(incomplete //'), ("rs", 'r###"open "#'),
    ("c", "before /* missing"), ("js", "const broken = /[/*]"),
    ("cs", '@"partial'), ("go", "s := `unfinished"),
])
def test_incomplete_syntax_preserves_source(extension, source):
    """清单路径不允许未闭合语法导致尾部源码丢失。"""
    result = CommentStripper().process(source, STORE.rule_for_extension(extension))
    assert result.uncertain and result.code == source
