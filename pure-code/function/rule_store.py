"""
PureCode 语言注释规则存储

负责内置规则加载（插件 config/default_rules.json，随插件发布只读）、
用户自定义规则持久化（框架 DataProvider PRIVATE 命名空间）以及二者合并
（同名规则用户覆盖优先）。
"""

import json
from pathlib import Path

from core.data.data_provider import DataProviderError
from core.interfaces import DataNamespace, IDataProvider
from utils.i_logger import ILogger

from .models import FIELD_NAME, normalize_rule, validate_rule
from .rule_edit import edited_rules
from .rule_snapshot import RuleSnapshot

# ===== 常量 =====
DEFAULT_RULES_RELATIVE_PATH = Path("config") / "default_rules.json"
USER_OVERRIDES_KEY = "language_rule_overrides"
MODULE_NAME = "pure-code.rule_store"
PLUGIN_TYPE_ID = "pure-code"


class RuleStorageError(RuntimeError):
    """已注入的私有存储读写失败，调用方应提示重试并保留当前编辑内容。"""

    REGISTRATION = "语言规则存储注册失败"
    READ = "用户语言规则读取失败"
    INVALID = "用户语言规则格式错误"
    WRITE = "用户语言规则保存失败"
    MESSAGES = frozenset({REGISTRATION, READ, INVALID, WRITE})


class RuleStore:
    """
    语言注释规则注册表

    内置规则随插件发布只读；用户可新增语言或覆盖内置语言，
    覆盖数据经 DataProvider 持久化（插件卸载时可随数据清除）。
    未注入 DataProvider 或插件 ID 时降级为内存态。已配置的存储失败时显式报错。
    """

    def __init__(
        self,
        plugin_dir: Path,
        data_provider: "IDataProvider | None" = None,
        plugin_id: "str | None" = None,
        logger: "ILogger | None" = None,
    ) -> None:
        """从插件目录加载内置规则，私有规则按插件 UUID 在每次操作开始时读取。"""
        self._plugin_dir = Path(plugin_dir)
        self._data_provider = data_provider
        self._plugin_id = plugin_id
        self._logger = logger
        # 框架不在插件加载期代办 DataProvider 注册，首次读写前须自行确保
        self._registered = self._ensure_registered()
        self._builtin_rules: list[dict] = self._load_builtin_rules()
        self._memory_overrides: list[dict] = []

    @property
    def memory_only(self) -> bool:
        """未注入数据服务或插件 UUID 时返回 True，变更仅当前实例可见。"""
        return self._data_provider is None or not self._plugin_id

    def snapshot(self) -> RuleSnapshot:
        """一次读取并合并规则，返回独立快照。私有数据读取失败抛出 RuleStorageError。"""
        # 框架分别创建 API 和界面服务，PRIVATE 写入不触发订阅通知。
        return RuleSnapshot(self._builtin_rules, self._load_user_overrides())

    def effective_rules(self) -> list[dict]:
        """返回含 builtin 标记的最新规则副本列表，读取失败抛出 RuleStorageError。"""
        return list(self.snapshot().by_name.values())

    def rule_for_extension(self, extension: str) -> "dict | None":
        """按扩展名返回最新规则或 None，读取失败抛出 RuleStorageError。"""
        return self.snapshot().rule_for_extension(extension)

    def save_user_rule(self, rule: dict) -> list[str]:
        """校验并保存规则字典，返回错误列表（成功为空），读写失败抛出 RuleStorageError。"""
        errors = validate_rule(rule)
        if errors:
            return errors
        normalized = normalize_rule(rule)
        overrides = [
            item for item in self._load_user_overrides()
            if item[FIELD_NAME] != normalized[FIELD_NAME]
        ]
        overrides.append(normalized)
        self._persist_overrides(overrides)
        return []

    def save_edit(self, rule: dict, previous: str | None = None) -> list[str]:
        """保存编辑器表单，previous 指向改名前的规则。无效时返回错误，冲突或存储失败上抛。"""
        errors = validate_rule(rule)
        if errors:
            return errors
        overrides = self._load_user_overrides()
        current = RuleSnapshot(self._builtin_rules, overrides)
        changes = edited_rules(current, overrides, normalize_rule(rule), previous)
        self._persist_overrides(changes)
        return []

    def delete_language(self, name: str) -> bool:
        """
        删除用户新增的自定义语言（内置语言不可删除，应使用 restore_builtin）

        Args:
            name: 语言名称

        Returns:
            是否删除成功

        Raises:
            RuleStorageError: 读取或保存用户规则失败
        """
        if self.is_builtin(name):
            return False
        return self._remove_override(name)

    def restore_builtin(self, name: str) -> bool:
        """
        恢复内置语言默认规则（删除该语言的用户覆盖）

        Args:
            name: 内置语言名称

        Returns:
            是否恢复成功（语言非内置或本就没有覆盖时返回 False）

        Raises:
            RuleStorageError: 读取或保存用户规则失败
        """
        if not self.is_builtin(name):
            return False
        return self._remove_override(name)

    def is_builtin(self, name: str) -> bool:
        """判断指定名称是否为内置语言"""
        return any(rule[FIELD_NAME] == name for rule in self._builtin_rules)

    def is_overridden(self, name: str) -> bool:
        """按名称判断当前是否存在用户规则，读取失败抛出 RuleStorageError。"""
        return any(rule[FIELD_NAME] == name for rule in self._load_user_overrides())

    def _remove_override(self, name: str) -> bool:
        """从用户覆盖中移除指定名称并持久化，返回是否有变更"""
        overrides = self._load_user_overrides()
        remaining = [item for item in overrides if item[FIELD_NAME] != name]
        if len(remaining) == len(overrides):
            return False
        self._persist_overrides(remaining)
        return True

    def _ensure_registered(self) -> bool:
        """按 UUID 注册私有存储。界面与 API 同时注册时，复查是否已有一方成功。"""
        if self.memory_only:
            return False
        try:
            if self._data_provider.get_plugin_info(self._plugin_id) is None:
                self._data_provider.register_plugin(self._plugin_id, PLUGIN_TYPE_ID)
        except DataProviderError as exc:
            if self._plugin_info_safely() is None:
                self._log_error(f"插件数据注册失败: {exc}")
                return False
        return True

    def _plugin_info_safely(self) -> "dict | None":
        """容错读取插件注册信息（异常时返回 None）"""
        try:
            return self._data_provider.get_plugin_info(self._plugin_id)
        except DataProviderError:
            return None

    def _load_builtin_rules(self) -> list[dict]:
        """加载并规范化内置规则文件，文件缺失/损坏时降级为空并记日志"""
        path = self._plugin_dir / DEFAULT_RULES_RELATIVE_PATH
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            self._log_error(f"内置语言规则加载失败: {path}（{exc}）")
            return []
        rules = raw.get("rules") if isinstance(raw, dict) else None
        return self._normalize_rule_list(rules if isinstance(rules, list) else [], "内置")

    def _load_user_overrides(self) -> list[dict]:
        """读取最新覆盖。已配置的存储故障时终止操作，避免按空列表覆盖已有数据。"""
        if self.memory_only:
            return self._memory_overrides
        if not self._registered:
            self._registered = self._ensure_registered()
        if not self._registered:
            raise RuleStorageError(RuleStorageError.REGISTRATION)
        try:
            raw = self._data_provider.get_plugin_data(
                self._plugin_id, USER_OVERRIDES_KEY, DataNamespace.PRIVATE, default=[]
            )
        except DataProviderError as exc:
            self._registered = False
            self._log_error(f"用户语言规则读取失败: {exc}")
            raise RuleStorageError(RuleStorageError.READ) from exc
        if not isinstance(raw, list):
            self._log_error("用户语言规则格式错误，预期为列表")
            raise RuleStorageError(RuleStorageError.INVALID)
        return self._normalize_rule_list(raw, "用户")

    def _normalize_rule_list(self, raw_rules: list, source: str) -> list[dict]:
        """校验并规范化规则列表，非法条目跳过并记 WARNING"""
        normalized: list[dict] = []
        for item in raw_rules:
            errors = validate_rule(item)
            if errors:
                name = item.get(FIELD_NAME) if isinstance(item, dict) else item
                self._log_warning(f"{source}规则「{name}」非法已跳过: {'；'.join(errors)}")
                continue
            normalized.append(normalize_rule(item))
        return normalized

    def _persist_overrides(self, overrides: list[dict]) -> None:
        """写入整份新规则。存储失败不发布未保存的变更，允许用户重试。"""
        if self.memory_only:
            self._memory_overrides = overrides
            self._log_warning("DataProvider 不可用，用户语言规则仅保留在内存")
            return
        try:
            self._data_provider.set_plugin_data(
                self._plugin_id,
                USER_OVERRIDES_KEY,
                overrides,
                DataNamespace.PRIVATE,
                notify=False,
            )
        except DataProviderError as exc:
            self._log_error(f"用户语言规则保存失败: {exc}")
            raise RuleStorageError(RuleStorageError.WRITE) from exc

    def _log_warning(self, message: str) -> None:
        """记录 WARNING 日志（logger 缺失时静默降级）"""
        if self._logger is not None:
            self._logger.warning(MODULE_NAME, message)

    def _log_error(self, message: str) -> None:
        """记录 ERROR 日志（logger 缺失时静默降级）"""
        if self._logger is not None:
            self._logger.error(MODULE_NAME, message)
