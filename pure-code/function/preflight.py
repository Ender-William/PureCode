"""按一次规则快照对有序清单执行源文件检查、净化与取舍。"""

import json
from hashlib import sha256
from pathlib import Path
from typing import Callable

from utils.i_logger import ILogger

from .comment_stripper import CommentStripper
from .manifest import Action, Choice, Entry, Manifest, ReviewOptions
from .operation import checkpoint
from .rule_snapshot import RuleSnapshot
from .source_reader import MAX_BATCH_BYTES, EmptyKind, Issue, Source, is_private

MODULE_NAME = "pure-code.preflight"
DEPENDENCY_DIRS = frozenset({"vendor", "third_party", "third-party", "thirdparty", "external", "packages"})
Reader = Callable[[Path, str, str, int], Source]
Progress = Callable[[str, int, int], None]


def _warnings(path: Path, rule: dict | None) -> list[Issue]:
    """按相对路径提示配置或外部依赖，不推断著作权归属。"""
    warnings = []
    if is_private(path):
        warnings.append(Issue.PRIVATE)
    if any(part.casefold() in DEPENDENCY_DIRS for part in path.parts[:-1]):
        warnings.append(Issue.DEPENDENCY)
    if not rule:
        warnings.append(Issue.UNKNOWN)
    return warnings


def _decide(issues: list[Issue], action: Action, keep_unmatched: bool, empty: EmptyKind | None) -> bool:
    """空正文始终跳过，自动模式默认避开敏感配置，人工纳入需显式指定。"""
    if empty is not None:
        issues.append(Issue.EMPTY)
    if action == Action.EXCLUDE:
        issues.append(Issue.EXCLUDED)
    if action == Action.ORIGINAL:
        issues.append(Issue.ORIGINAL)
    if Issue.EMPTY in issues or Issue.EXCLUDED in issues:
        return False
    if action != Action.AUTO:
        return True
    return (Issue.PRIVATE not in issues and Issue.UNCERTAIN not in issues
            and (keep_unmatched or Issue.UNKNOWN not in issues))


class Preflight:
    """一次性清单构建器，读取、净化和导出共享相同的决定。"""

    def __init__(self, rules: RuleSnapshot, stripper: CommentStripper, options: ReviewOptions,
                 reader: Reader, logger: ILogger | None) -> None:
        """注入同一批规则、只读输入函数、净化开关及宿主日志。"""
        self._rules = rules
        self._stripper = stripper
        self._options = options
        self._read = reader
        self._logger = logger

    def inspect(self, root: Path, files: list[str], progress: Progress) -> Manifest:
        """按原顺序取样，文件读取失败按行显示，进度由调用者封送。"""
        root = root.resolve()
        entries = []
        budget = MAX_BATCH_BYTES
        for index, relative in enumerate(files):
            progress(relative, index, len(files))
            checkpoint()
            choice = self._options.choices.get(relative, Choice())
            source = (Source(issue=Issue.EXCLUDED) if choice.action == Action.EXCLUDE
                      else self._read(root, relative, choice.encoding, budget))
            budget -= source.size
            entry = self._entry(relative, source, choice)
            entries.append(entry)
            self._log_issues(entry)
        data = json.dumps(self._rules.by_name, sort_keys=True, ensure_ascii=False)
        return Manifest(tuple(entries), sha256(data.encode()).hexdigest())

    def _entry(self, relative: str, source: Source, choice: Choice) -> Entry:
        """错误文件只显示原因，正常文件提供候选正文，支持原样保留。"""
        path = Path(relative)
        rule = self._rules.rule_for_extension(path.suffix)
        language = rule["name"] if rule else ""
        if source.issue:
            return Entry(relative, language, source, "", (source.issue,), False, choice)
        issues = _warnings(path, rule)
        empty = source.empty_kind
        code = source.text
        if choice.action != Action.ORIGINAL:
            code = self._clean(code, rule, issues, empty)
            if empty is None and (not code or code.isspace()):
                empty = EmptyKind.AFTER_CLEANUP
        included = _decide(issues, choice.action, self._options.keep_unmatched, empty)
        return Entry(relative, language, source, code, tuple(issues), included, choice, rule, empty)

    def _clean(self, text: str, rule: dict | None, issues: list[Issue], empty: EmptyKind | None) -> str:
        """空源直接应用空行选项，避免让语法分析把空白误报为异常代码。"""
        if empty is not None:
            return "" if self._options.remove_blank_lines else text
        result = self._stripper.process(text, rule, self._options.remove_blank_lines)
        if result.uncertain:
            issues.append(Issue.UNCERTAIN)
        return result.code

    def _log_issues(self, entry: Entry) -> None:
        """日志仅包含相对路径和原因码。"""
        if entry.issues and self._logger:
            reasons = [issue.value for issue in entry.issues]
            if entry.empty_kind:
                reasons.append(entry.empty_kind.value)
            codes = ", ".join(reasons)
            self._logger.warning(MODULE_NAME, f"检查文件 {entry.path}（{codes}）")
