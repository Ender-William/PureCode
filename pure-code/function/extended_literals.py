"""增补规则的原始字符串、标识符和注释前缀。只进行词法扫描，不解释源码。"""

import re

from .literal_types import Literal, bounded
from .script_literals import SCRIPT_STRATEGIES

SWIFT_RAW = re.compile(r'(#+)("""|")')
DART_RAW = re.compile(r"""r('''|"{3}|'|")""")
SQL_TAG = re.compile(r"\$(?:[a-zA-Z_]\w*)?\$")
LUA_OPEN = re.compile(r"(--)?\[(=*)\[")
TRIPLE = '"""'
CSS_URL = re.compile(r"url\(\s*", re.IGNORECASE)


def _swift(text: str, at: int) -> Literal | None:
    if at and text[at - 1] == "#":
        return None
    match = SWIFT_RAW.match(text, at)
    return bounded(text, match.end(), match[2] + match[1]) if match else None


def _dart(text: str, at: int) -> Literal | None:
    match = DART_RAW.match(text, at)
    return bounded(text, match.end(), match[1]) if match else None


def _jvm(text: str, at: int) -> Literal | None:
    """三引号原始文本中的反斜杠不转义结束标记。"""
    if text.startswith(TRIPLE, at):
        return bounded(text, at + len(TRIPLE), TRIPLE)
    if text[at] == "`":
        return bounded(text, at + 1, "`")
    return None


def _sql(text: str, at: int) -> Literal | None:
    """保护 PostgreSQL 美元定界文本、方括号标识符及成对单引号。"""
    if text[at] == "[":
        return _doubled(text, at, "]")
    if text[at] in "'\"`":
        return _doubled(text, at, text[at])
    tag = SQL_TAG.match(text, at)
    return bounded(text, tag.end(), tag[0]) if tag else None


def _doubled(text: str, at: int, quote: str) -> Literal:
    start = at + 1
    while (end := text.find(quote, start)) >= 0:
        if not text.startswith(quote * 2, end):
            return Literal(end + 1)
        start = end + 2
    return Literal(len(text), True)


def _lua(text: str, at: int) -> Literal | None:
    """Lua 长括号中的等号数量须与对应结束标记相同。"""
    match = LUA_OPEN.match(text, at)
    if not match:
        return None
    closing = "]" + match[2] + "]"
    if match[1]:
        return Literal(match.end(), block_end=closing)
    return bounded(text, match.end(), closing)


def _stylesheet(text: str, at: int) -> Literal | None:
    """保护未加引号的 URL，避免 SCSS 将协议分隔符当成行注释。"""
    match = CSS_URL.match(text, at)
    if not match or text.startswith(("'", '"'), match.end()):
        return None
    return bounded(text, match.end(), ")")


EXTRA_STRATEGIES = {
    **SCRIPT_STRATEGIES,
    "Kotlin": ('"`', _jvm), "Scala": ('"`', _jvm),
    "Swift": ("#", _swift), "Dart": ("r", _dart),
    "SQL": ("$['\"`", _sql), "Lua": ("-[", _lua),
    "CSS": ("uU", _stylesheet), "SCSS": ("uU", _stylesheet),
}
