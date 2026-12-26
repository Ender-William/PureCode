"""脚本的多行文本、指令、属性和参数展开保护。"""

import re

from .literal_types import Literal, bounded

SHELL_HERE = re.compile(r"""<<(-?)[ \t]*(['"]?)([a-zA-Z_]\w*)\2(?=\s|;|$)""")
PHP_HERE = re.compile(r"""<<<[ \t]*(['"]?)([a-zA-Z_]\w*)\1[ \t]*\n""")
POWERSHELL_HERE = re.compile(r"""@(['"])[ \t]*\n""")
SHELL_SEPARATORS = ";&|()<>"
RUBY_HERE = re.compile(r"""<<([-~]?)(['"]?)([a-zA-Z_]\w*)\2(?=\s|;|$)""")
RUBY_QUOTES = {"{": "}", "(": ")", "[": "]", "<": ">"}
RUBY_PERCENT = re.compile(r"%[qQwWiIrxs]?([^\w\s])")


def _until_line(text: str, start: int, closing: str) -> Literal:
    """结束标记只在新行起点有效，允许的缩进和终止字符由语言决定。"""
    end = re.compile("^" + closing, re.MULTILINE).search(text, start)
    return Literal(end.end()) if end else Literal(len(text), True)


def _shell(text: str, at: int) -> Literal | None:
    """保留解释器指令、参数长度、词内井号、单引号和常见 here-document。"""
    char = text[at]
    if char == "#":
        if not at and text.startswith("#!"):
            return Literal(len(text.partition("\n")[0]))
        if at and not text[at - 1].isspace() and text[at - 1] not in SHELL_SEPARATORS:
            return Literal(at + 1)
    if char == "'":
        return bounded(text, at + 1, char)
    if char == "\\":
        return Literal(min(len(text), at + 2))
    if char != "<" or (at and text[at - 1] == "<"):
        return None
    marker = SHELL_HERE.match(text, at)
    if marker:
        padding = r"\t*" if marker[1] else ""
        return _until_line(text, marker.end(), padding + marker[3] + "$")
    return None


def _powershell(text: str, at: int) -> Literal | None:
    marker = POWERSHELL_HERE.match(text, at)
    if marker:
        return _until_line(text, marker.end(), marker[1] + "@")
    if text[at] == "`":
        return Literal(min(len(text), at + 2))
    if text[at] == "'":
        return bounded(text, at + 1, "'")
    return None


def _php(text: str, at: int) -> Literal | None:
    if text.startswith("#[", at):
        return Literal(at + 1)
    if text.startswith("?>", at) and text[at + 2:].strip():
        # 混合模板的 HTML 超出 PHP 词法规则，宁可让用户核对原文。
        return Literal(len(text), True)
    marker = PHP_HERE.match(text, at)
    if marker:
        return _until_line(text, marker.end(), r"[ \t]*" + marker[2] + r"\b")
    return None


def _ruby(text: str, at: int) -> Literal | None:
    """保留首行指令、百分号成对字符串和单个多行字面文本。"""
    if not at and text.startswith("#!"):
        return Literal(len(text.partition("\n")[0]))
    here = RUBY_HERE.match(text, at)
    if here:
        indent = r"[ \t]*" if here[1] else ""
        return _until_line(text, here.end(), indent + here[3] + "$")
    marker = RUBY_PERCENT.match(text, at)
    if marker and marker[1] != "=":
        return _ruby_percent(text, marker.end(), marker[1])
    if text.startswith("=begin", at) and at and text[at - 1] != "\n":
        return Literal(at + 1)
    return None


def _ruby_percent(text: str, index: int, opening: str) -> Literal:
    closing = RUBY_QUOTES.get(opening, opening)
    depth = 1
    while index < len(text):
        char = text[index]
        if char == "\\":
            index += 2
            continue
        if char == closing:
            depth -= 1
        elif char == opening:
            depth += 1
        index += 1
        if not depth:
            return Literal(index)
    return Literal(len(text), True)


SCRIPT_STRATEGIES = {
    "Shell": ("#'<\\", _shell), "PowerShell": ("@`'", _powershell),
    "PHP": ("#<?", _php), "Ruby": ("#<%=", _ruby),
}
