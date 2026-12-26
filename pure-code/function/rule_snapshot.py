"""将一次读取的语言规则与内置规则合并，供列表展示和整批文件导出。"""

from copy import deepcopy

from .models import FIELD_BUILTIN, FIELD_EXTENSIONS, FIELD_NAME, normalize_extension


class RuleSnapshot:
    """一次操作独享的规则副本。按名称用于编辑，按扩展名用于批量匹配。"""

    def __init__(self, builtin: list[dict], overrides: list[dict]) -> None:
        """合并已规范化的内置规则和用户覆盖，同名替换保留原位置。"""
        self.by_name = {rule[FIELD_NAME]: {**rule, FIELD_BUILTIN: True}
                        for rule in deepcopy(builtin)}
        self.overridden = {rule[FIELD_NAME] for rule in overrides}
        for rule in deepcopy(overrides):
            name = rule[FIELD_NAME]
            self.by_name[name] = {**rule, FIELD_BUILTIN: name in self.by_name}
        self._by_extension: dict[str, dict] = {}
        for rule in self.by_name.values():
            for extension in rule[FIELD_EXTENSIONS]:
                # 多条规则声明同一扩展名时，保持原来从前向后首次命中的语义。
                self._by_extension.setdefault(extension, rule)

    def rule_for_extension(self, extension: str) -> dict | None:
        """按扩展名（可省略前导点，忽略大小写）返回快照中的规则，未命中返回 None。"""
        return self._by_extension.get(normalize_extension(extension))
