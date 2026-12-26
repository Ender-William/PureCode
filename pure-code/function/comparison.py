"""为逐文件对照和未保存规则试跑提供同一套输入约束与清理逻辑。"""

from dataclasses import dataclass

from .comment_stripper import Cleaned, CommentStripper
from .manifest import Action, Choice, Entry
from .markup import EMBEDDED, bind_languages
from .models import normalize_rule, validate_rule
from .rule_samples import SAMPLES

# 限制交互式差异计算的最坏开销，大文件改用两栏分页阅读，实际导出仍为完整正文。
DIFF_CHARS = 48_000
DIFF_LINES = 1_000
DIFF_LINE_CHARS = 450
SAMPLE_CHARS = 12_000
PAGE_CHARS = 32_000


def can_compare(text: str) -> bool:
    """限制长行或过大文本进入字符级差异计算。"""
    if len(text) > DIFF_CHARS or text.count("\n") >= DIFF_LINES:
        return False
    return all(len(line) <= DIFF_LINE_CHARS for line in text.split("\n"))


@dataclass(frozen=True, slots=True)
class Comparison:
    """对照使用清单内的规则快照。应用后返回到主界面复查整份文档。"""

    entry: Entry
    remove_blank_lines: bool

    @property
    def keep_source(self) -> bool:
        """是否已明确指定保留原文。"""
        return self.entry.choice.action == Action.ORIGINAL

    def choice(self, original: bool) -> Choice:
        """切换原文时保留手动编码，取消原文后恢复自动决定。"""
        current = self.entry.choice
        if original == self.keep_source:
            return current
        return Choice(Action.ORIGINAL if original else Action.AUTO, current.encoding)

    def preview(self, original: bool, remove_blank_lines: bool) -> Cleaned:
        """复用当前正文，仅在用户切换开关后重新净化单个文件。"""
        if original:
            return Cleaned(self.entry.source.text)
        if not self.keep_source and remove_blank_lines == self.remove_blank_lines:
            return Cleaned(self.entry.code)
        return CommentStripper().process(self.entry.source.text, self.entry.rule, remove_blank_lines)


def try_rule(rule: dict, sample: str, remove_blank_lines: bool) -> Cleaned:
    """用未保存的规则试跑有限样例，配置无效或样例超长时抛出 ValueError。"""
    errors = validate_rule(rule)
    if errors or len(sample) > SAMPLE_CHARS:
        raise ValueError("规则无效或样例超长")
    prepared = bind_languages(normalize_rule(rule), rule.get(EMBEDDED, {}))
    return CommentStripper().process(sample, prepared, remove_blank_lines)


def example_for(rule: dict) -> str:
    """按输入规则构造可替换的本地试跑样例，不读取任何项目文本。"""
    if rule.get("line_comments"):
        mark = rule["line_comments"][0] + " note"
    elif rule.get("block_comments"):
        start, end = rule["block_comments"][0]
        mark = f"{start} note {end}"
    else:
        return ""
    sample = SAMPLES.get(rule.get("name"), "")
    if mark in sample:
        return sample
    return f'{mark}\nvalue = 42   {mark}\n\ntext = "{mark}"\n'
