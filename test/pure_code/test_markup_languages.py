"""标记语言在正文、属性、原文区、嵌入脚本与试跑之间保持一致。"""

from pathlib import Path
from unittest.mock import Mock

import pytest
from docx import Document

from pure_code.function.comment_stripper import CommentStripper
from pure_code.function.comparison import example_for, try_rule
from pure_code.function.manifest import ReviewOptions
from pure_code.function.markup import EMBEDDED
from pure_code.function.rule_store import RuleStore
from pure_code.service import PureCodeService

STORE = RuleStore(Path(__file__).resolve().parents[2] / "pure-code")


@pytest.mark.parametrize("ext", ["html", "xml", "vue"])
def test_script_examples_and_output(ext, tmp_path, monkeypatch):
    """界面试跑使用同一份嵌入配置，对外有效规则不泄漏内部引用。"""
    monkeypatch.setattr("pure_code.service.LoggerManager", Mock)
    service = PureCodeService()
    assert all(EMBEDDED not in item for item in service.list_supported_languages())
    rule = STORE.rule_for_extension(ext)
    sample = example_for(rule)
    cleaned = try_rule(rule, sample, True)
    assert "note" not in cleaned.code and not cleaned.uncertain
    src = tmp_path / ("main." + ext)
    src.write_text(sample, encoding="utf-8")
    report = service.review_files(tmp_path, [src.name], ReviewOptions(True, True))
    assert report.entries[0].code == cleaned.code
    path = tmp_path / "markup.docx"
    service.run_export(tmp_path, [src.name], path, revision=report.revision, remove_blank_lines=True)
    assert "\n".join(p.text for p in Document(path).paragraphs[2:]) == cleaned.code


@pytest.mark.parametrize("ext,fragment", [
    ("vue", """<p>{{ '<!-- keep -->' }}</p>"""),
    ("xml", "<![CDATA[<!-- keep -->\n\nmore]]>"),
    ("xaml", """<?example attrib='<!-- keep -->'?>"""),
    ("html", "<p>It's ready</p>"),
    ("html", '<span title="a > b &amp; <!-- keep -->">Text</span>'),
    ("htm", "<textarea><!-- keep -->\n\nstuff</textarea>"),
    ("html", "<pre>\n\n<!-- keep -->\n\n</pre>"),
    ("html", "<!--[if IE]>keep<![endif]-->"),
    ("html", """<script type="text/plain"> <!-- untouched --> // keep </script>"""),
    ("vue", """<style lang="less">p { /* untouched */ }</style>"""),
    ("vue", """<script src="index.ts" />"""),
])
def test_only_markup_comments_removed(ext, fragment):
    """文本里的撇号、标签属性、CDATA、未识别嵌入类型不应触发错误截断。"""
    result = CommentStripper().process(fragment + "<!-- drop -->", STORE.rule_for_extension(ext), True)
    assert result.code == fragment and not result.uncertain


@pytest.mark.parametrize("ext,tag,text,tail", [
    ("html", 'script type="module"', 'const url = "https://example.org";', "// remove"),
    ("vue", 'script setup lang="ts"', "const x: number = 3;", "/* remove */"),
    ("vue", "script", r"const rx = /[/*]/g;", "// remove"),
    ("vue", "style scoped", 'p { content: "/* data */"; }', "/* remove */"),
    ("vue", 'style lang="scss"', ".a { background: url(https://example.org/a); }", "// remove"),
])
def test_script_and_style_segments(ext, tag, text, tail):
    """内嵌块中的注释也按实际子语言处理。"""
    source = f"<{tag}>\n{text} {tail}\n</{tag.split()[0]}>"
    result = CommentStripper().process(source, STORE.rule_for_extension(ext), True)
    assert result.code == source.replace(" " + tail, "") and not result.uncertain


@pytest.mark.parametrize("text", ["<script>x = 1", "<!-- never", "<style>/* unfinished</style>", "<a title='"])
def test_incomplete_markup(text):
    """任一片段无法确认时保留整份原文。"""
    source = "<!-- before -->\n" + text
    result = CommentStripper().process(source, STORE.rule_for_extension("vue"), True)
    assert result.uncertain and result.code == source


def test_user_rule_applies_to_embedded_code():
    """自定义 JavaScript 注释仍在嵌入片段和试跑中使用。"""
    store = RuleStore(Path(__file__).resolve().parents[2] / "pure-code")
    assert not store.save_user_rule({"name": "JavaScript", "extensions": ["js"], "line_comments": ["##"]})
    text = "<script>call() // keep ## remove\n</script>"
    result = try_rule(store.rule_for_extension("html"), text, True)
    assert result.code == "<script>call() // keep\n</script>"


def test_custom_markup_markers_disable_extra_syntax():
    """用户替换注释符后按自定义语法执行。"""
    rule = {**STORE.rule_for_extension("xml"), "block_comments": [["[!", "!]"]]}
    assert try_rule(rule, "<!--keep-->[!drop!]", True).code == "<!--keep-->"
