"""
PureCode 项目目录扫描

递归扫描用户选择的项目目录：统计全部文件扩展名（供文件类型粗选）、
产出默认顺序的文件相对路径列表（深度优先、每层按名称字母序）。
"""

import os
import stat
from dataclasses import dataclass, field
from pathlib import Path

from utils.i_logger import ILogger

from .exclusions import Exclusions
from .models import normalize_extension
from .operation import checkpoint

# ===== 常量 =====
MODULE_NAME = "pure-code.project_scanner"
NO_EXTENSION = ""
ZERO_SIZE_PREFIX = "0:"

# 扫描时默认跳过的目录名：版本控制、依赖目录与常见缓存/构建产物，
# 避免 node_modules/.git 等噪声文件淹没文件树（软著材料只关心自有源码）
SKIP_DIR_NAMES = frozenset({
    ".git", ".svn", ".hg",
    "node_modules", "__pycache__", ".venv", "venv",
    ".idea", ".vscode", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".tox",
    "dist", "build", "out", "target", "bin", "obj",
})


@dataclass
class ScanResult:
    """
    目录扫描结果（纯数据）

    Attributes:
        root: 项目根目录绝对路径
        files: 全部文件的相对路径列表（posix 分隔符，默认顺序）
        extension_counts: 扩展名 → 文件数（无扩展名以 "" 为键）
    """

    root: str
    files: list[str] = field(default_factory=list)
    extension_counts: dict[str, int] = field(default_factory=dict)
    recognized: set[str] = field(default_factory=set)
    stamps: dict[str, str] = field(default_factory=dict)

    @property
    def zero_byte_paths(self) -> set[str]:
        """复用扫描时的大小和时间戳，只标记已确认大小为零的普通文件。"""
        return {path for path, stamp in self.stamps.items() if stamp.startswith(ZERO_SIZE_PREFIX)}


class ProjectScanner:
    """
    项目目录扫描器

    仅读取目录结构与文件元信息，不读取/修改任何文件内容。
    """

    def __init__(self, logger: "ILogger | None" = None) -> None:
        """
        Args:
            logger: 框架日志器，可为 None（静默降级）
        """
        self._logger = logger

    def scan(self, root: "str | Path", *, track_changes: bool = False,
             exclude_patterns: tuple[str, ...] = ()) -> ScanResult:
        """按默认顺序扫描根目录。可选收集文件元信息或按相对路径模式剪枝。

        目录不存在抛出 NotADirectoryError，模式无效抛出 ValueError。
        """
        root_path = Path(root)
        if not root_path.is_dir():
            raise NotADirectoryError(f"无效的项目目录: {root}")
        result = ScanResult(root=str(root_path))
        self._walk(root_path, result, track_changes, Exclusions(exclude_patterns))
        self._log_info(f"扫描完成: {root_path}，共 {len(result.files)} 个文件")
        return result

    def filter_by_extensions(
        self, files: list[str], selected_extensions: set[str]
    ) -> list[str]:
        """
        按粗选扩展名过滤文件列表（保持原有顺序）

        Args:
            files: 文件相对路径列表
            selected_extensions: 选中的扩展名集合（含 "" 表示无扩展名）

        Returns:
            过滤后的相对路径列表
        """
        names = {normalize_extension(ext) if ext else NO_EXTENSION for ext in selected_extensions}
        return [rel for rel in files if Path(rel).suffix.lower() in names]

    def _walk(self, root_path: Path, result: ScanResult, track_changes: bool, excluded: Exclusions) -> None:
        """os.walk 自顶向下遍历，目录与文件名就地排序形成默认顺序"""
        for dir_path, dir_names, file_names in os.walk(
            root_path, onerror=self._on_walk_error
        ):
            checkpoint()
            folder = Path(dir_path)
            dir_names[:] = self._folders(root_path, folder, dir_names, excluded)
            for file_name in sorted(file_names, key=str.lower):
                checkpoint()
                absolute = folder / file_name
                relative = absolute.relative_to(root_path).as_posix()
                if excluded.matches(relative):
                    continue
                result.files.append(relative)
                if track_changes:
                    result.stamps[relative] = self._stamp(absolute)
                ext = absolute.suffix.lower()
                result.extension_counts[ext] = result.extension_counts.get(ext, 0) + 1

    @staticmethod
    def _folders(root: Path, parent: Path, names: list[str], excluded: Exclusions) -> list[str]:
        """先剪枝再遍历，禁止通过连接点、符号链接或已排除目录向下扫描。"""
        kept = []
        for name in names:
            path = parent / name
            if name.casefold() in SKIP_DIR_NAMES or path.is_junction() or path.is_symlink():
                continue
            if not excluded.matches(path.relative_to(root).as_posix(), directory=True):
                kept.append(name)
        return sorted(kept, key=str.lower)

    def _stamp(self, path: Path) -> str:
        """仅读尺寸和最后修改时间。无法取元信息时按变化处理。"""
        try:
            meta = path.lstat()
            if not stat.S_ISREG(meta.st_mode):
                return ""
            return f"{meta.st_size}:{meta.st_mtime_ns}"
        except OSError as error:
            self._log_warning(f"读取文件元信息失败：{path.name}（{error}）")
            return ""

    def _on_walk_error(self, error: OSError) -> None:
        """os.walk 错误回调：目录不可读等异常跳过并记 WARNING，不中断扫描"""
        self._log_warning(f"目录访问失败已跳过: {error}")

    def _log_info(self, message: str) -> None:
        """记录 INFO 日志（logger 缺失时静默降级）"""
        if self._logger is not None:
            self._logger.info(MODULE_NAME, message)

    def _log_warning(self, message: str) -> None:
        """记录 WARNING 日志（logger 缺失时静默降级）"""
        if self._logger is not None:
            self._logger.warning(MODULE_NAME, message)
