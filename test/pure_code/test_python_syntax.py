"""Python 语法感知清理，不执行样本源码。"""

import ast
from pathlib import Path

import pytest

from pure_code.function.comment_stripper import CommentStripper
from pure_code.function.manifest import Action, Choice, ReviewOptions
from pure_code.function.rule_store import RuleStore
from pure_code.function.source_reader import Issue
from pure_code.function.export_pipeline import ExportPipeline

PLUGIN_DIR = Path(__file__).resolve().parents[2] / "pure-code"


@pytest.fixture
def rule():
    """真实内置 Python 规则。"""
    return RuleStore(PLUGIN_DIR).rule_for_extension(".py")


@pytest.mark.parametrize("source", [
    'print(\n    """实际参数"""\n)\n',
    'values = [\n  """value""",\n  """value2""",\n]\n',
    'x = """开头  \n\n   \n# remains\n结尾""" # drop\n',
    'x = f"""begin {1 + 2}  \n\n\n# remains\nend""" # drop\n',
    'x = r"""begin\n\n\nend""" # drop\n',
    'def f():\n    """only body"""\n',
    'def f():\n    return (\n      """result"""\n    )\n',
    'x = "中文" # comment\n"""standalone after an assignment"""\n',
    '"""doc"""; print("same line") # note\n',
    'x = "中文" # comment\nprint(f"{x!r} # text")',
])
def test_string_semantics_without_blanks(source, rule):
    """除了约定删除的文档语句，样本语法树必须逐字段相同。"""
    result = CommentStripper().process(source, rule, True)
    assert not result.uncertain
    assert ast.dump(ast.parse(result.code)) == ast.dump(ast.parse(source))
    assert "# drop" not in result.code


def test_only_actual_docstrings_are_removed(rule):
    """模块、类、函数及异步函数中的独立文档行可删除。"""
    source = ('r"""module"""\nclass A:\n    """class"""  # note\n    def f(self):\n'
              '        """函数\n        说明"""\n        return """text""" # code\n'
              'async def run():\n    """async"""\n    return 1\n')
    assert CommentStripper().strip(source, rule) == (
        'class A:\n    def f(self):\n        return """text"""\nasync def run():\n    return 1')


def test_override_and_unparseable_text(rule):
    """覆盖注释符优先，无法解析的默认 Python 样本不丢失内容。"""
    source = 'x = 1 # keep ## remove\n'
    custom = {**rule, "line_comments": ["##"]}
    assert CommentStripper().process(source, custom).code == "x = 1 # keep"
    unclosed = 'print(\n """keep"""\n'
    result = CommentStripper().process(unclosed, rule, True)
    assert result.uncertain and result.code == unclosed


def test_invalid_requires_explicit_decision(tmp_path):
    """语法可疑的文件默认等待确认，可逐个保留原文。"""
    (tmp_path / "a.py").write_bytes(b"print(\n")
    pipeline = ExportPipeline(RuleStore(PLUGIN_DIR))
    checked = pipeline.inspect(tmp_path, ["a.py"], ReviewOptions())
    assert checked.entries[0].issues == (Issue.UNCERTAIN,)
    assert not checked.blocks()
    options = ReviewOptions(choices={"a.py": Choice(Action.ORIGINAL)})
    kept = pipeline.inspect(tmp_path, ["a.py"], options)
    assert kept.blocks()[0].code == "print(\n"
