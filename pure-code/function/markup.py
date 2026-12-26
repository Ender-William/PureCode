"""保护标记语言的属性、原文区与 CDATA，按已生效的规则处理受支持的嵌入语言。"""

import re
from typing import Callable

from .literal_types import Literal, bounded

MARKUP = frozenset({"HTML", "XML", "Vue"})
EMBEDDED = "_embedded"
EMBEDDED_LANGUAGES = ("JavaScript", "TypeScript", "CSS", "SCSS")
TAG = re.compile(r"<(/?)([A-Za-z][\w.:-]*)(?=[\s/>])")
TAG_END = re.compile(r"""[>'"]""")
RAW_TAGS = frozenset({"script", "style", "textarea", "pre", "title"})
CLOSING = {tag: re.compile(rf"</{tag}\s*>", re.IGNORECASE) for tag in RAW_TAGS}
ATTRIBUTE = re.compile(r"""\s(lang|type)\s*=\s*["']?([^\s"'>]+)""", re.IGNORECASE)
SCRIPT = {
    "": "JavaScript", "module": "JavaScript", "text/javascript": "JavaScript",
    "application/javascript": "JavaScript", "js": "JavaScript", "ts": "TypeScript",
    "text/typescript": "TypeScript", "javascript": "JavaScript", "typescript": "TypeScript",
}
STYLE = {"": "CSS", "text/css": "CSS", "css": "CSS", "scss": "SCSS"}
MARKERS = (("<![CDATA[", "]]>"), ("<?", "?>"), ("<!--[if", "-->"))


def bind_languages(rule: dict, rules: dict[str, dict]) -> dict:
    """附加当前快照中的四种嵌入语言，不回写配置或对外接口元数据。"""
    if rule.get("name") not in MARKUP:
        return rule
    return {**rule, EMBEDDED: {key: rules[key] for key in EMBEDDED_LANGUAGES if key in rules}}


def enabled(rule: dict) -> bool:
    """只有默认标记组合启用补充语法，用户自定义分隔符则交给通用引擎。"""
    return (rule["name"] in MARKUP and rule["block_comments"] == [["<!--", "-->"]]
            and not rule["string_delimiters"] and not rule["line_comments"])


def _tag_end(text: str, start: int) -> Literal:
    """允许属性文本中含大于号和形似注释的字面串。"""
    while match := TAG_END.search(text, start):
        if match[0] == ">":
            return Literal(match.end())
        quote = bounded(text, match.end(), match[0])
        if quote.unfinished:
            return quote
        start = quote.end
    return Literal(len(text), True)


class Markup:
    """一次处理单个标记文件，未知的脚本或样式类型按原文保留。"""

    def __init__(self, rule: dict, clean: Callable, remove_blank: bool) -> None:
        self._name = rule["name"]
        self._rules = rule.get(EMBEDDED, {})
        self._clean = clean
        self._remove_blank = remove_blank

    def __call__(self, text: str, at: int) -> Literal | None:
        """仅消耗受保护的标记，普通 HTML 注释交回既有块注释扫描。"""
        if self._name == "Vue" and text.startswith("{{", at):
            return bounded(text, at + 2, "}}")
        for start, end in MARKERS:
            if text.startswith(start, at):
                return bounded(text, at + len(start), end)
        tag = TAG.match(text, at)
        if not tag:
            return None
        opening = _tag_end(text, tag.end())
        if tag[1] or self._name == "XML" or opening.unfinished:
            return opening
        name = tag[2].lower()
        if name not in RAW_TAGS or text[opening.end - 2:opening.end] == "/>":
            return opening
        return self._block(text, at, name, opening.end)

    def _block(self, text: str, at: int, tag: str, start: int) -> Literal:
        closing = CLOSING[tag].search(text, start)
        if not closing:
            return Literal(len(text), True)
        header = text[at:start]
        attrs = {key.lower(): value.lower() for key, value in ATTRIBUTE.findall(header)}
        grammar = SCRIPT if tag == "script" else STYLE if tag == "style" else {}
        language = grammar.get(attrs.get("lang", attrs.get("type", "")))
        if language not in self._rules:
            return Literal(closing.end())
        content = text[start:closing.start()]
        result = self._clean(content, self._rules[language], self._remove_blank)
        if result.uncertain:
            return Literal(closing.end(), True)
        return Literal(closing.end(), replacement=header + _edges(content, result.code) + closing[0])


def _edges(before: str, after: str) -> str:
    """保持嵌入区首尾的换行，避免代码与开始或结束标签粘连。"""
    if before.startswith("\n") and not after.startswith("\n"):
        after = "\n" + after
    if before.endswith("\n") and not after.endswith("\n"):
        after += "\n"
    return after
