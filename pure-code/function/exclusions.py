"""项目相对路径的排除条件。只匹配扫描索引，不展开系统路径，不读取文件内容。"""

import re
from dataclasses import dataclass
from fnmatch import translate
from functools import lru_cache
from pathlib import PurePosixPath

from .operation import checkpoint

PATTERN_LIMIT = 96
PATTERN_LENGTH = 240
PATTERN_CACHE = 256
RECURSIVE = "**"
COMMON_EXCLUSIONS = ("vendor/", "third_party/", "third-party/", "generated/", "*.min.js", "*.min.css", "*.map")
INVALID_PATTERN = "排除规则应使用项目相对路径，不能包含盘符、父目录、空路径段或无效通配符。"


def normalize_patterns(values: object) -> tuple[str, ...]:
    """剔除空行、重复项并统一斜杠，非法模式抛出 ValueError。"""
    if not isinstance(values, (list, tuple)) or len(values) > PATTERN_LIMIT:
        raise ValueError(INVALID_PATTERN)
    result = {}
    for raw in values:
        if not isinstance(raw, str):
            raise ValueError(INVALID_PATTERN)
        value = raw.strip().replace("\\", "/")
        if value.startswith("./"):
            value = value[2:]
        if not value and not raw.strip():
            continue
        if not _valid(value):
            raise ValueError(INVALID_PATTERN)
        result.setdefault(value.casefold(), value)
    return tuple(result.values())


def _valid(value: str) -> bool:
    if not value or len(value) > PATTERN_LENGTH or value.startswith(("!", "/")):
        return False
    if ":" in value or any(ord(char) < 32 for char in value):
        return False
    for part in value.removesuffix("/").split("/"):
        if part in ("", ".", "..") or (RECURSIVE in part and part != RECURSIVE):
            return False
    return True


@dataclass(frozen=True, slots=True)
class _Pattern:
    """无斜杠的名称匹配任意层。多段路径始于根目录，尾斜杠仅匹配目录。"""

    parts: tuple[re.Pattern | None, ...]
    folders: bool
    anywhere: bool

    def matches(self, parts: tuple[str, ...], directory: bool) -> bool:
        limit = len(parts) - int(self.folders and not directory)
        if self.anywhere:
            return any(self.parts[0].fullmatch(name) for name in parts[:limit])
        # 维护可达的路径分段位置，避免多个 ** 组合产生递归回溯。
        positions = {0}
        for matcher in self.parts:
            if matcher is None:
                positions = set(range(min(positions), limit + 1))
            else:
                positions = {i + 1 for i in positions if i < limit and matcher.fullmatch(parts[i])}
            if not positions:
                return False
        return True


@lru_cache(maxsize=PATTERN_CACHE)
def _compile(value: str) -> _Pattern:
    folders = value.endswith(("/", "/**"))
    value = value.removesuffix("/")
    anywhere = "/" not in value and value != RECURSIVE
    value = value.removesuffix("/**")
    tokens = (None if part == RECURSIVE else re.compile(translate(part)) for part in value.split("/"))
    return _Pattern(tuple(tokens), folders, anywhere)


class Exclusions:
    """一批文件只编译一组规则，界面、已保存方案与 API 共用相同匹配语义。"""

    def __init__(self, patterns: list[str] | tuple[str, ...] = ()) -> None:
        self.patterns = normalize_patterns(patterns)
        self._rules = tuple(_compile(value.casefold()) for value in self.patterns)

    def matches(self, relative: str, directory: bool = False) -> bool:
        """返回扫描到的相对路径自身或任一上级目录是否被排除。"""
        if not self._rules:
            return False
        parts = tuple(relative.replace("\\", "/").casefold().split("/"))
        return any(rule.matches(parts, directory) for rule in self._rules)

    def remaining(self, files: list[str]) -> list[str]:
        """保留原顺序，过滤时只访问内存里的相对路径。"""
        return [path for path in files if not self.matches(path)]

    def excluded_counts(self, files: list[str]) -> dict[str, int]:
        """按类型汇总命中的文件数，切换类型时不必反复匹配路径。"""
        counts = {}
        if not self._rules:
            return counts
        for path in files:
            checkpoint()
            if self.matches(path):
                extension = PurePosixPath(path).suffix.lower()
                counts[extension] = counts.get(extension, 0) + 1
        return counts
