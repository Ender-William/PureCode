"""
PureCode 去注释引擎

默认 Python 使用语法树与词法记号。通用规则使用逐字符状态机，
保留用户的自定义注释和字符串界定符。

设计要点：
- 状态四态：NORMAL / IN_STRING / IN_LINE_COMMENT / IN_BLOCK_COMMENT；
- 同位置记号冲突时按「行首文档字符串 → 字符串界定符 → 单行注释 →
  块注释」优先级匹配，同类多记号按最长匹配优先（引擎内部固定策略，
  由规则数据预编译排序）；
- 行首文档字符串启发式：docstrings 字段中的界定符仅在当前行已扫描
  部分为纯空白（行首/仅缩进）时按块注释剥离；赋值或参数位置出现的
  同一界定符仍按字符串处理（词法上二者无法严格区分，此为折中）；
- 字符串字面量内容（含换行）原样保留，防止误删字符串内的注释符；
- 块注释内换行保留行边界（注释产生的空行随后按行语义丢弃）；
- 行语义：剥离后整行为空且该行曾含注释 → 丢弃整行；原始空行保留；
  行尾注释剥离后去除尾部空白。
"""

import re
from dataclasses import dataclass, field
from enum import Enum, auto

from .literals import BACKTICK, JAVASCRIPT, literal_strategy
from .markup import Markup, enabled as markup_enabled
from .models import (
    FIELD_BLOCK_COMMENTS,
    FIELD_DOCSTRINGS,
    FIELD_ESCAPE_CHAR,
    FIELD_LINE_COMMENTS,
    FIELD_NESTED_BLOCK,
    FIELD_STRING_DELIMITERS,
)
from .operation import checkpoint
from .python_cleaner import clean_python, standard_python

SCAN_STEP = 4096


class _State(Enum):
    """扫描状态枚举"""

    NORMAL = auto()
    IN_STRING = auto()
    IN_LINE_COMMENT = auto()
    IN_BLOCK_COMMENT = auto()


class _StripSession:
    """
    单文件剥离会话（内部实现）

    持有规则编译产物与扫描状态，经状态→处理方法的分发表驱动扫描，
    避免 if-elif 长链与布尔标志堆砌。
    """

    def __init__(self, rule: dict, clean, remove_blank: bool = False) -> None:
        """编译已校验的规则，将同类记号按长度降序排列。"""
        self._template_depths = []
        self._uncertain = False
        self._special_chars, self._literal = literal_strategy(rule)
        if markup_enabled(rule):
            self._special_chars, self._literal = "<{", Markup(rule, clean, remove_blank)
        self._prepare(rule)
        self._state = _State.NORMAL
        self._string_end = ""
        self._block_start = ""
        self._block_end = ""
        self._block_depth = 0
        self._line_buf: list[str] = []
        self._out_lines: list[str] = []
        self._had_comment = False
        self._source = ""

    def _prepare(self, rule: dict) -> None:
        self._string_delims = sorted(
            rule[FIELD_STRING_DELIMITERS], key=len, reverse=True)
        self._docstring_delims = sorted(
            rule.get(FIELD_DOCSTRINGS) or [], key=len, reverse=True)
        self._line_tokens = sorted(
            rule[FIELD_LINE_COMMENTS], key=len, reverse=True)
        self._block_pairs = sorted(
            rule[FIELD_BLOCK_COMMENTS], key=lambda pair: len(pair[0]), reverse=True)
        self._escape = rule[FIELD_ESCAPE_CHAR]
        self._nested = bool(rule[FIELD_NESTED_BLOCK])
        self._js = rule["name"] in JAVASCRIPT
        self._php = rule["name"] == "PHP"
        self._separate = rule["name"] not in ("CSS", "SCSS") and any(start == "/*" for start, _ in self._block_pairs)
        markers = [*self._docstring_delims, *self._string_delims, *self._line_tokens]
        triggers = "".join(token[0] for token in markers + [pair[0] for pair in self._block_pairs])
        self._next = re.compile("[" + re.escape(triggers + self._special_chars + "\n{}") + "]")

    @property
    def unfinished(self) -> bool:
        """未闭合的语法结构需要保留原文以待复核。"""
        return bool(self._template_depths) or self._uncertain or self._state in {
            _State.IN_BLOCK_COMMENT, _State.IN_STRING}

    def run(self, source: str, remove_blank_lines: bool = False) -> str:
        """逐字符扫描，只在字符串外移除空行。"""
        self._source = source
        handlers = {
            _State.NORMAL: self._step_normal,
            _State.IN_STRING: self._step_in_string,
            _State.IN_LINE_COMMENT: self._step_in_line_comment,
            _State.IN_BLOCK_COMMENT: self._step_in_block_comment,
        }
        index = next_check = 0
        while index < len(source):
            if index >= next_check:
                checkpoint()
                next_check = index + SCAN_STEP
            index = handlers[self._state](index)
        if self._line_buf or self._had_comment:
            self._flush_line()
        if remove_blank_lines:
            return "\n".join(line for line in self._out_lines if line.strip())
        return "\n".join(self._out_lines)

    def _step_normal(self, index: int) -> int:
        """NORMAL 态：识别字符串/注释入口，其余字符原样输出"""
        if self._source[index] == "\n":
            self._flush_line()
            return index + 1
        if self._template_depths and self._source[index] in "{}":
            return self._template_brace(index)
        for matcher in (self._special, self._try_enter_docstring, self._try_enter_string,
                        self._try_enter_line_comment, self._try_enter_block_comment):
            next_index = matcher(index)
            if next_index is not None:
                return next_index
        # 普通标识符和空格整段复制，避免对每个字符轮询全部记号。
        match = self._next.search(self._source, index + 1)
        end = match.start() if match else len(self._source)
        self._emit(self._source[index:end])
        return end

    def _special(self, index: int) -> int | None:
        """原始字符串、正则表达式和数字分隔符先于通用规则判断。"""
        if self._source[index] not in self._special_chars:
            return None
        match = self._literal(self._source, index)
        if match is None:
            return None
        if match.block_end:
            return self._enter_block_comment(index, self._source[index:match.end], match.block_end)
        self._uncertain = self._uncertain or match.unfinished
        self._emit(self._source[index:match.end] if match.replacement is None else match.replacement)
        return match.end

    def _template_brace(self, index: int) -> int:
        """模板表达式的花括号成对计数，字符串内的花括号由字符串态消费。"""
        char = self._source[index]
        self._emit(char)
        self._template_depths[-1] += 1 if char == "{" else -1
        if not self._template_depths[-1]:
            self._template_depths.pop()
            self._state = _State.IN_STRING
            self._string_end = BACKTICK
        return index + 1

    def _try_enter_docstring(self, index: int) -> "int | None":
        """行首启发式：当前行仅空白时，文档字符串界定符按块注释剥离"""
        delimiter = self._match_token(self._docstring_delims, index)
        if not delimiter or not self._line_so_far_blank():
            return None
        return self._enter_block_comment(index, delimiter, delimiter)

    def _try_enter_string(self, index: int) -> "int | None":
        """命中字符串界定符则进入字符串态（内容原样保留）"""
        delimiter = self._match_token(self._string_delims, index)
        if not delimiter:
            return None
        self._emit(delimiter)
        self._state = _State.IN_STRING
        self._string_end = delimiter
        return index + len(delimiter)

    def _try_enter_line_comment(self, index: int) -> "int | None":
        """命中单行注释符则进入行注释态"""
        token = self._match_token(self._line_tokens, index)
        if not token:
            return None
        self._had_comment = True
        self._state = _State.IN_LINE_COMMENT
        return index + len(token)

    def _try_enter_block_comment(self, index: int) -> "int | None":
        """命中块注释起始符则进入块注释态"""
        pair = self._match_block_start(index)
        if not pair:
            return None
        return self._enter_block_comment(index, pair[0], pair[1])

    def _enter_block_comment(self, index: int, start: str, end: str) -> int:
        """进入块注释态并返回起始符之后的索引"""
        self._had_comment = True
        self._state = _State.IN_BLOCK_COMMENT
        self._block_start, self._block_end = start, end
        self._block_depth = 1
        return index + len(start)

    def _line_so_far_blank(self) -> bool:
        """判断当前行已扫描部分是否为纯空白（行首启发式依据）"""
        return not "".join(self._line_buf).strip()

    def _step_in_string(self, index: int) -> int:
        """IN_STRING 态：字符串内容原样保留，处理转义与闭合定界符"""
        if self._js and self._string_end == BACKTICK and self._source.startswith("${", index):
            self._template_depths.append(1)
            self._state = _State.NORMAL
            self._emit("${")
            return index + 2
        if self._escape and self._source.startswith(self._escape, index):
            end = min(index + len(self._escape) + 1, len(self._source))
            self._emit(self._source[index:end])  # 转义符与转义字符原样保留
            return end
        if self._source.startswith(self._string_end, index):
            self._emit(self._string_end)
            self._state = _State.NORMAL
            return index + len(self._string_end)
        self._emit(self._source[index])
        return index + 1

    def _step_in_line_comment(self, index: int) -> int:
        """IN_LINE_COMMENT 态：吞掉注释内容，遇换行结束并冲刷该行"""
        if self._php and self._source.startswith("?>", index):
            self._state = _State.NORMAL
            return index
        if self._source[index] == "\n":
            self._flush_line()
            self._state = _State.NORMAL
        return index + 1

    def _step_in_block_comment(self, index: int) -> int:
        """IN_BLOCK_COMMENT 态：吞掉注释内容，支持嵌套计数，保留换行行边界"""
        # 块注释可跨行：持续标记当前行含注释，保证注释致空的行被丢弃
        self._had_comment = True
        if self._source[index] == "\n":
            self._flush_line()
            return index + 1
        # 起止符相同（文档字符串）时禁止嵌套计数，否则起始符会被误计为嵌套
        # 导致永远无法闭合
        if (self._nested and self._block_start != self._block_end
                and self._source.startswith(self._block_start, index)):
            self._block_depth += 1
            return index + len(self._block_start)
        if self._source.startswith(self._block_end, index):
            self._block_depth -= 1
            if self._block_depth == 0:
                self._state = _State.NORMAL
                self._separate_tokens(index + len(self._block_end))
            return index + len(self._block_end)
        return index + 1

    def _separate_tokens(self, end: int) -> None:
        """C 风格块注释承担分隔作用，避免两个标识符或运算符合并。"""
        if not self._separate or self._block_start != "/*" or not self._line_buf or end >= len(self._source):
            return
        left = self._line_buf[-1][-1]
        right = self._source[end]
        if not (left.isspace() or right.isspace() or left in "([{" or right in ",;)]}"):
            self._emit(" ")

    def _match_token(self, tokens: list[str], index: int) -> "str | None":
        """在指定位置按最长匹配优先命中记号表中的任一记号为字符串界定符/单行注释符"""
        for token in tokens:
            if self._source.startswith(token, index):
                return token
        return None

    def _match_block_start(self, index: int) -> "list | None":
        """在指定位置命中块注释起始符，返回对应起止对"""
        for pair in self._block_pairs:
            if self._source.startswith(pair[0], index):
                return pair
        return None

    def _emit(self, text: str) -> None:
        """向当前行缓冲追加输出文本"""
        self._line_buf.append(text)

    def _flush_line(self) -> None:
        """
        冲刷当前行：内容非空则保留（去尾部空白）；注释致空的行丢弃；
        原始空行原样保留
        """
        text = "".join(self._line_buf)
        if text.strip():
            self._out_lines.append(text.rstrip())
        elif not self._had_comment:
            self._out_lines.append("")
        self._line_buf = []
        self._had_comment = False


@dataclass(frozen=True, slots=True)
class Cleaned:
    """清理结果。语法不确定时保留原始文本并明确标记。"""

    code: str = field(repr=False)
    uncertain: bool = False


class CommentStripper:
    """每个文件独立会话。标准 Python 与通用规则均提供一致的预览入口。"""

    def strip(self, source: str, rule: dict) -> str:
        """按已有纯文本接口移除注释，保留通用规则处理不完整代码片段的语义。"""
        text = _normalize(source)
        if standard_python(rule):
            result = clean_python(text, rule, False)
            return text if result is None else result
        return _StripSession(rule, self.process).run(text)

    def process(self, source: str, rule: dict | None, remove_blank_lines: bool = False) -> Cleaned:
        """为清单、试跑与导出生成正文，无法可靠完成时返回带复核标记的原文。"""
        text = _normalize(source)
        if rule is None:
            code = "\n".join(line for line in text.split("\n") if line.strip()) if remove_blank_lines else text
            return Cleaned(code)
        if standard_python(rule):
            result = clean_python(text, rule, remove_blank_lines)
            return Cleaned(text, True) if result is None else Cleaned(result)
        session = _StripSession(rule, self.process, remove_blank_lines)
        code = session.run(text, remove_blank_lines)
        return Cleaned(text, True) if session.unfinished else Cleaned(code)


def _normalize(source: str) -> str:
    """统一外部试跑与实际读取的换行。"""
    return source.replace("\r\n", "\n").replace("\r", "\n")
