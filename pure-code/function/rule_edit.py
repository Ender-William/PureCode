"""规则编辑器的覆盖保护和就地改名策略。"""

from .models import FIELD_BUILTIN, FIELD_EXTENSIONS, FIELD_NAME
from .rule_snapshot import RuleSnapshot


class RuleConflict(ValueError):
    """用发生冲突的名称和扩展名定位实际生效的规则。"""

    def __init__(self, owner: str, extension: str = "") -> None:
        self.owner = owner
        self.extension = extension
        super().__init__(f"规则冲突：{extension} {owner}")


def edited_rules(snapshot: RuleSnapshot, overrides: list[dict], rule: dict, previous: str | None) -> list[dict]:
    """生成单次持久化列表；新增不覆盖同名，重命名不遗留副本，保留旧优先顺序。"""
    name = rule[FIELD_NAME]
    original = snapshot.by_name.get(previous)
    if previous and (not original or (original[FIELD_BUILTIN] and name != previous)):
        raise RuleConflict(previous)
    for existing in snapshot.by_name:
        if existing.casefold() == name.casefold() and existing != previous:
            raise RuleConflict(existing)
    _check_extensions(snapshot, rule, previous)
    if original and previous in snapshot.overridden:
        return [rule if row[FIELD_NAME] == previous else row for row in overrides]
    return [*overrides, rule]


def _check_extensions(snapshot: RuleSnapshot, rule: dict, previous: str | None) -> None:
    """阻止引入新的重复扩展名；允许继续维护具有历史冲突的记录。"""
    previous_exts = snapshot.by_name[previous][FIELD_EXTENSIONS] if previous else ()
    for extension in rule[FIELD_EXTENSIONS]:
        winner = snapshot.rule_for_extension(extension)
        if winner and extension not in previous_exts:
            raise RuleConflict(winner[FIELD_NAME], extension)
