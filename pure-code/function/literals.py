"""按语言识别特殊字面量，返回完整保留的区间终点，不解析或执行表达式。"""

import re
from dataclasses import dataclass
from typing import Callable

JAVASCRIPT = frozenset({"JavaScript", "TypeScript"})
CPP_RAW = re.compile(r'R"([^\s()\\]{0,16})\(')
RUST_RAW = re.compile(r'r(#{0,255})"')
CSHARP_RAW = re.compile(r'"{3,}')
REGEX_KEYWORDS = frozenset({
    "return", "case", "throw", "yield", "typeof", "void", "delete", "await", "in",
    "instanceof", "new", "of", "else", "do",
})
REGEX_PREFIX = "({[=,:;!?&|+-*%^~<>/"
NUMERIC_DIGITS = frozenset("0123456789abcdefABCDEF")
DOUBLE_QUOTE = '"'
BACKTICK = "`"


@dataclass(frozen=True, slots=True)
class Literal:
    """未闭合时保留余下源码并提示用户复核。"""

    end: int
    unfinished: bool = False


def _bounded(text: str, start: int, marker: str) -> Literal:
    end = text.find(marker, start)
    if end < 0:
        return Literal(len(text), True)
    return Literal(end + len(marker))


def _cpp(text: str, at: int) -> Literal | None:
    """C++ 数字分隔符不开始字符常量，原始字符串按用户定界符结束。"""
    if text[at] == "'" and at and at + 1 < len(text):
        if text[at - 1] in NUMERIC_DIGITS and text[at + 1] in NUMERIC_DIGITS:
            return Literal(at + 1)
    raw = CPP_RAW.match(text, at)
    return _bounded(text, raw.end(), ")" + raw[1] + '"') if raw else None


def _rust(text: str, at: int) -> Literal | None:
    raw = RUST_RAW.match(text, at)
    return _bounded(text, raw.end(), '"' + raw[1]) if raw else None


def _csharp(text: str, at: int) -> Literal | None:
    """逐字串以双写引号转义，反斜杠不转义结束引号。"""
    raw = CSHARP_RAW.match(text, at)
    if raw:
        return _bounded(text, raw.end(), raw[0])
    if not text.startswith(('@"', '@$"'), at):
        return None
    index = text.index('"', at) + 1
    while index < len(text):
        quote = text.find('"', index)
        if quote < 0:
            break
        if not text.startswith('""', quote):
            return Literal(quote + 1)
        index = quote + 2
    return Literal(len(text), True)


def _regex_position(text: str, at: int) -> bool:
    """仅在表达式起始位置识别正则，排除通常的除法和自增自减。"""
    end = at
    while end and text[end - 1].isspace():
        end -= 1
    if not end:
        return True
    if text[end - 1] in REGEX_PREFIX:
        return text[max(0, end - 2):end] not in ("++", "--")
    start = end
    while start and (text[start - 1].isalnum() or text[start - 1] in "_$"):
        start -= 1
    return text[start:end] in REGEX_KEYWORDS


def _javascript(text: str, at: int) -> Literal | None:
    """正则字符组中的 / 和转义斜杠均不能作为注释开头。"""
    if text[at] != "/" or text.startswith(("//", "/*"), at) or not _regex_position(text, at):
        return None
    index = at + 1
    in_group = False
    while index < len(text) and text[index] != "\n":
        char = text[index]
        if char == "\\":
            index += 2
            continue
        if char in "[]":
            in_group = char == "["
        if char == "/" and not in_group:
            return Literal(index + 1)
        index += 1
    return Literal(len(text), True)


def _go(text: str, at: int) -> Literal | None:
    if text[at] == BACKTICK:
        return _bounded(text, at + 1, BACKTICK)
    return None


SPECIAL = {
    "C++": ("R'", _cpp), "C#": ('@"', _csharp), "Rust": ("r", _rust),
    "Go": (BACKTICK, _go), **{name: ("/", _javascript) for name in JAVASCRIPT},
}


def literal_strategy(rule: dict) -> tuple[str, Callable | None]:
    """显式关掉相应字符串界定符时禁用对应的补充判断，保留自定义规则。"""
    name = rule["name"]
    required = BACKTICK if name == "Go" else DOUBLE_QUOTE
    if required not in rule["string_delimiters"]:
        return "", None
    return SPECIAL.get(name, ("", None))
