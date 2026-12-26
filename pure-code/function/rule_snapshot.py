"""将一次读取的语言规则与内置规则合并，供列表展示和整批文件导出。"""

from copy import deepcopy

from .markup import bind_languages
from .models import FIELD_BUILTIN, FIELD_EXTENSIONS, FIELD_NAME, normalize_extension


# 已安装版本曾按这九种内置规则、用户规则依次取首次命中。扩充语言不能改变既有项目的归属。
ORIGINAL_LANGUAGES = frozenset({
    "Python", "C", "C++", "C#", "Java", "JavaScript", "TypeScript", "Go", "Rust",
})


class RuleSnapshot:
    """一次操作独享的规则副本。按名称用于编辑，按扩展名用于批量匹配。"""

    def __init__(self, builtin: list[dict], overrides: list[dict]) -> None:
        """合并已规范化的内置规则和用户覆盖，同名替换保留原位置。"""
        self.by_name = {rule[FIELD_NAME]: {**rule, FIELD_BUILTIN: True} for rule in deepcopy(builtin)}
        self.overridden = {rule[FIELD_NAME] for rule in overrides}
        for rule in deepcopy(overrides):
            name = rule[FIELD_NAME]
            self.by_name[name] = {**rule, FIELD_BUILTIN: name in self.by_name}
        self._by_extension = self._index(overrides)

    def _index(self, overrides: list[dict]) -> dict[str, dict]:
        """展示时仍将自定义项放在末尾；匹配时确保新内置规则不会抢占已有扩展名。"""
        prior = [name for name in self.by_name if name in ORIGINAL_LANGUAGES]
        custom = [item[FIELD_NAME] for item in overrides]
        result = {}
        for name in dict.fromkeys([*prior, *custom, *self.by_name]):
            rule = self.by_name[name]
            for extension in rule[FIELD_EXTENSIONS]:
                result.setdefault(extension, rule)
        return result

    def rule_for_extension(self, extension: str) -> dict | None:
        """按扩展名（可省略前导点，忽略大小写）返回快照中的规则，未命中返回 None。"""
        rule = self._by_extension.get(normalize_extension(extension))
        return self.for_processing(rule) if rule else None

    def for_processing(self, rule: dict) -> dict:
        """为实际清理或未保存试跑附带同一批嵌入语言的生效规则。"""
        return bind_languages(rule, self.by_name)
