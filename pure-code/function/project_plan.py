"""项目方案只含文件元信息和操作选择。不保存源码，敏感配置每次重新确认。"""

import ntpath
from dataclasses import dataclass, field
from pathlib import Path

from .exclusions import Exclusions, normalize_patterns
from .manifest import Action, Choice, ReviewOptions
from .source_reader import MANUAL_ENCODINGS, is_private

LAST_SESSION = ""
SCHEMA = 1
MAX_NAME = 64
MAX_NAMED_PLANS = 12


def _strings(values: object, relative: bool = False) -> tuple[str, ...]:
    """持久化列表严格校验，拒绝将记录中的外部路径作为输入。"""
    if not isinstance(values, list) or not all(isinstance(value, str) for value in values):
        raise ValueError("项目方案不是字符串列表")
    if relative and any(not _safe_name(value) for value in values):
        raise ValueError("项目方案包含无效相对路径")
    return tuple(dict.fromkeys(values))


def _safe_name(value: str) -> bool:
    return (bool(value) and not value.startswith("/") and not ntpath.isabs(value)
            and not any(ch in value for ch in (":", "\\", "\0"))
            and not set(value.split("/")).intersection({"", ".", ".."}))


def _choices(raw: dict) -> dict[str, Choice]:
    """逐项校验编码和动作；忽略旧记录中对敏感配置的放行决定。"""
    if not isinstance(raw, dict):
        raise ValueError("文件记录格式无效")
    values = {}
    for path in _strings(list(raw), relative=True):
        action, encoding = raw[path]
        if not isinstance(encoding, str) or (encoding and encoding not in MANUAL_ENCODINGS):
            raise ValueError("文件编码无效")
        choice = Choice(Action(action), encoding)
        if not is_private(Path(path)) or choice.action == Action.EXCLUDE:
            values[path] = choice
    return values


def _bool(value: object) -> bool:
    if not isinstance(value, bool):
        raise ValueError("处理选项格式无效")
    return value


@dataclass(frozen=True, slots=True)
class ProjectPlan:
    """一次项目会话或命名方案。文件选择与顺序均为项目相对路径。"""

    stamps: dict[str, str]
    extensions: tuple[str, ...]
    checked: tuple[str, ...]
    order: tuple[str, ...]
    options: ReviewOptions
    output: str = ""
    document: dict = field(default_factory=dict)
    patterns: tuple[str, ...] = ()

    def dump(self) -> dict:
        """只写入可恢复的字段，丢弃项目范围外的旧选择与敏感文件授权。"""
        choices = {path: [choice.action.value, choice.encoding] for path, choice in self.options.choices.items()
                   if path in self.stamps and (choice.action == Action.EXCLUDE or not is_private(Path(path)))}
        return {
            "stamps": self.stamps, "extensions": list(self.extensions), "checked": list(self.checked),
            "order": list(self.order), "keep_unmatched": self.options.keep_unmatched,
            "remove_blank_lines": self.options.remove_blank_lines, "choices": choices,
            "output": self.output, "document": self.document, "patterns": list(self.patterns),
        }

    @classmethod
    def parse(cls, data: dict) -> "ProjectPlan":
        """还原项目记录，格式异常时上抛以避免自动覆盖旧数据。"""
        stamps = data["stamps"]
        if not isinstance(stamps, dict) or not all(isinstance(v, str) for v in stamps.values()):
            raise ValueError("文件信息格式无效")
        _strings(list(stamps), relative=True)
        if not isinstance(data["output"], str) or not isinstance(data["document"], dict):
            raise ValueError("导出选项格式无效")
        options = ReviewOptions(_bool(data["keep_unmatched"]), _bool(data["remove_blank_lines"]),
                                _choices(data["choices"]))
        return cls(stamps, _strings(data["extensions"]), _strings(data["checked"], True),
                   _strings(data["order"], True), options, data["output"],
                   data["document"], normalize_patterns(_strings(data["patterns"])))


@dataclass(frozen=True, slots=True)
class ProjectChanges:
    """按路径、大小和修改时间识别增删改，改名按新增和缺失两项列出。"""

    added: tuple[str, ...]
    missing: tuple[str, ...]
    changed: tuple[str, ...]
    checked: tuple[str, ...]
    order: tuple[str, ...]
    choices: dict[str, Choice]

    @classmethod
    def compare(cls, plan: ProjectPlan, stamps: dict[str, str]) -> "ProjectChanges":
        """已有勾选、排序按当前扫描求交，变化文件不自动沿用过去的放行决定。"""
        previous = plan.stamps
        if plan.patterns:
            excluded = Exclusions(plan.patterns)
            previous = {path: meta for path, meta in previous.items() if not excluded.matches(path)}
            stamps = {path: meta for path, meta in stamps.items() if not excluded.matches(path)}
        added = tuple(path for path in stamps if path not in previous)
        missing = tuple(path for path in previous if path not in stamps)
        changed = tuple(path for path, value in stamps.items()
                        if path in previous and (not value or value != previous[path]))
        selected = tuple(path for path in plan.checked if path in stamps and path in previous)
        order = tuple(path for path in plan.order if path in stamps and path in previous)
        stable = stamps.keys() - set(changed) - set(added)
        choices = {path: choice for path, choice in plan.options.choices.items()
                   if path in stable or (path in stamps and choice.action == Action.EXCLUDE)}
        return cls(added, missing, changed, selected, order, choices)

    def restore(self, plan: ProjectPlan, current_extensions: set[str], include_new: bool) -> ProjectPlan:
        """仅在明确勾选时把新增文件纳入当前记录，保留新增文件对应的新扩展名。"""
        checked = self.checked
        extensions = set(plan.extensions) & current_extensions
        if include_new:
            checked += self.added
            extensions.update(Path(path).suffix.lower() for path in self.added)
        options = ReviewOptions(plan.options.keep_unmatched, plan.options.remove_blank_lines, self.choices)
        return ProjectPlan(plan.stamps, tuple(sorted(extensions)), checked, self.order, options,
                           plan.output, plan.document, plan.patterns)
