"""只读 Python 词法和语法分析。只删除独立的文档语句，保留参数、值和字符串内空行。"""

import ast
import io
import re
import token
import tokenize
import warnings
from dataclasses import dataclass, field

from .operation import checkpoint

SCOPES = (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
STRING_PARTS = frozenset({token.STRING, token.FSTRING_MIDDLE, token.TSTRING_MIDDLE})
STANDARD_DOC_MARKERS = frozenset({'"""', "'''"})
LITERAL_PREFIX = re.compile(r"^[rRuU]*")
# 限制一次构造的 Python AST 体量，超限只保留源文件供用户复核。
MAX_PARSE_CHARS = 2 * 1024 * 1024
MAX_PARSE_LINES = 60_000
TOKEN_BATCH = 2048


def standard_python(rule: dict) -> bool:
    """自定义注释、转义或字符串记号时仍尊重用户规则，避免语法策略抢占。"""
    return (rule["name"] == "Python" and rule["line_comments"] == ["#"]
            and not rule["block_comments"] and rule["escape_char"] == "\\"
            and set(rule["string_delimiters"]) == {'"', "'", '"""', "'''"}
            and set(rule.get("docstrings", ())).issubset(STANDARD_DOC_MARKERS))


@dataclass(slots=True)
class _Rows:
    """词法列按字符计，AST 按 UTF-8 字节计，分开处理避免有中文时错位。"""

    lines: list[str]
    comments: dict[int, int] = field(default_factory=dict)
    literal: set[int] = field(default_factory=set)
    discard: set[int] = field(default_factory=set)

    def tokens(self, source: str) -> None:
        """收集 # 注释的精确起点和多行字面量内需要逐字保留的行。"""
        for index, part in enumerate(tokenize.generate_tokens(io.StringIO(source).readline)):
            if index % TOKEN_BATCH == 0:
                checkpoint()
            row, column = part.start
            if part.type == token.COMMENT:
                self.comments[row] = column
            if part.type in STRING_PARTS and part.end[0] > row:
                self.literal.update(range(row, part.end[0]))

    def docstring(self, scope: ast.AST, markers: tuple[str, ...]) -> None:
        """只删匹配启用界定符的独占行，避免删除同一行内的实际语句。"""
        if not isinstance(scope, SCOPES) or not scope.body:
            return
        statement = scope.body[0]
        if not isinstance(statement, ast.Expr) or not isinstance(statement.value, ast.Constant):
            return
        value = statement.value
        if not isinstance(value.value, str) or (len(scope.body) == 1 and not isinstance(scope, ast.Module)):
            return
        start = self.lines[value.lineno - 1].encode()[value.col_offset:].decode()
        if not LITERAL_PREFIX.sub("", start).startswith(markers):
            return
        prefix = self.lines[statement.lineno - 1].encode()[:statement.col_offset]
        end = self.lines[statement.end_lineno - 1].encode()[statement.end_col_offset:].strip()
        if not prefix.strip() and (not end or end.startswith(b"#")):
            self.discard.update(range(statement.lineno, statement.end_lineno + 1))

    def render(self, remove_blank_lines: bool) -> str:
        """非字面量行裁去行尾空格，注释独占行连同行尾一并移除。"""
        output = []
        for row, text in enumerate(self.lines, 1):
            if row in self.discard:
                continue
            if row in self.literal:
                output.append(text)
                continue
            code = text[:self.comments.get(row)].rstrip()
            if code or (row not in self.comments and not remove_blank_lines):
                output.append(code)
        return "\n".join(output)


def clean_python(source: str, rule: dict, remove_blank_lines: bool) -> str | None:
    """按 Python 语法移除注释和选定的文档字符串。语法无法确认时返回 None。"""
    if len(source) > MAX_PARSE_CHARS or source.count("\n") > MAX_PARSE_LINES:
        return None
    rows = _Rows(source.removesuffix("\n").split("\n"))
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SyntaxWarning)
            tree = ast.parse(source)
            rows.tokens(source)
            markers = tuple(rule.get("docstrings", ()))
            for node in ast.walk(tree):
                rows.docstring(node, markers)
            result = rows.render(remove_blank_lines)
            ast.parse(result)
        return result
    except (SyntaxError, ValueError, RecursionError, tokenize.TokenError):
        return None
