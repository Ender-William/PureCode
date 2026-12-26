"""按插件 UUID 和 Windows 项目目录保存上次会话与命名方案。"""

import ntpath
from copy import deepcopy
from hashlib import sha256
from pathlib import Path

from core.data.data_provider import DataProviderError
from core.interfaces import DataNamespace, IDataProvider
from utils.i_logger import ILogger

from .project_plan import LAST_SESSION, MAX_NAME, MAX_NAMED_PLANS, SCHEMA, ProjectPlan

MODULE_NAME = "pure-code.project_store"
KEY_PREFIX = "project_plans_"
LAST_PATH_KEY = "last_project_path"


class ProjectStorageError(RuntimeError):
    """项目记录不可用。调用者可以照常导出，但不得谎报已记住。"""

    INVALID = "项目记录损坏或版本不受支持"
    UNAVAILABLE = "无法读写项目记录"
    NAME = "方案名称无效或方案数量已达上限"


def project_key(root: str | Path) -> str:
    """生成对 Windows 路径大小写、斜杠和末尾分隔符稳定的私有键。"""
    normalized = ntpath.normcase(ntpath.normpath(str(Path(root).absolute())))
    return KEY_PREFIX + sha256(normalized.encode()).hexdigest()


class ProjectStore:
    """以单个项目为读写粒度，避免每次保存回写其他项目和语言规则。"""

    def __init__(self, provider: IDataProvider | None, plugin_id: str | None, logger: ILogger) -> None:
        self._provider = provider
        self._id = plugin_id
        self._logger = logger
        self._memory = {}

    @property
    def memory_only(self) -> bool:
        """宿主未注入私有存储时仅保存本服务实例内的会话。"""
        return self._provider is None or not self._id

    def last_path(self) -> str:
        """返回上次保存的目录，用户点击继续前不扫描该路径。"""
        root = self._read(LAST_PATH_KEY, "")
        return root if isinstance(root, str) and "\0" not in root else ""

    def load(self, root: str | Path) -> dict[str, ProjectPlan]:
        """读取一组命名方案，空名称为自动保存的上次会话。损坏时拒绝自动写回。"""
        raw = self._read(project_key(root), {})
        if raw == {}:
            return {}
        try:
            if raw["schema"] != SCHEMA or not isinstance(raw["plans"], dict):
                raise ValueError(ProjectStorageError.INVALID)
            return {name: ProjectPlan.parse(data) for name, data in raw["plans"].items()}
        except (TypeError, KeyError, ValueError) as exc:
            self._logger.error(MODULE_NAME, f"项目记录无法解析：{type(exc).__name__}")
            raise ProjectStorageError(ProjectStorageError.INVALID) from exc

    def save(self, root: str | Path, plan: ProjectPlan, name: str = LAST_SESSION) -> None:
        """更新单个方案和最近目录，保留其他命名记录。存储失败显式上抛。"""
        plans = self.load(root)
        if name and (not name.strip() or len(name.strip()) > MAX_NAME):
            raise ProjectStorageError(ProjectStorageError.NAME)
        name = name.strip()
        if name and name not in plans and len(set(plans) - {LAST_SESSION}) >= MAX_NAMED_PLANS:
            raise ProjectStorageError(ProjectStorageError.NAME)
        plans[name] = plan
        self._write_plans(root, plans)
        if self.last_path() != str(root):
            self._write(LAST_PATH_KEY, str(root))

    def remove(self, root: str | Path, name: str) -> None:
        """明确删除单个方案，不影响上次会话或其他项目。"""
        plans = self.load(root)
        if name in plans:
            del plans[name]
            self._write_plans(root, plans)

    def forget(self, root: str | Path) -> None:
        """清空指定项目的私有内容。公开存储仅支持赋值，用空对象清除残留记录。"""
        self._write(project_key(root), {})
        if self.last_path() and project_key(self.last_path()) == project_key(root):
            self._write(LAST_PATH_KEY, "")

    def _write_plans(self, root: str | Path, plans: dict[str, ProjectPlan]) -> None:
        payload = {name: plan.dump() for name, plan in plans.items()}
        self._write(project_key(root), {"schema": SCHEMA, "plans": payload})

    def _read(self, key: str, default):
        if self.memory_only:
            return deepcopy(self._memory.get(key, default))
        try:
            return self._provider.get_plugin_data(self._id, key, DataNamespace.PRIVATE, default=default)
        except DataProviderError as error:
            self._logger.error(MODULE_NAME, f"读取项目记录失败：{error}")
            raise ProjectStorageError(ProjectStorageError.UNAVAILABLE) from error

    def _write(self, key: str, value) -> None:
        if self.memory_only:
            self._memory[key] = deepcopy(value)
            return
        try:
            self._provider.set_plugin_data(self._id, key, value, DataNamespace.PRIVATE, notify=False)
        except DataProviderError as error:
            self._logger.error(MODULE_NAME, f"写入项目记录失败：{error}")
            raise ProjectStorageError(ProjectStorageError.UNAVAILABLE) from error
