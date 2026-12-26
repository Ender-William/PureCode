"""一次检查的只读文件清单与可序列化摘要，正文与元数据分离。"""

import json
from dataclasses import dataclass, field
from enum import StrEnum
from functools import cached_property
from hashlib import sha256

from .document_exporter import FileBlock
from .layout_estimate import LineMetrics
from .source_reader import EmptyKind, Issue, Source


class Action(StrEnum):
    """单个文件的处理决定，默认遵循检查建议。"""

    AUTO = "auto"
    INCLUDE = "include"
    ORIGINAL = "original"
    EXCLUDE = "exclude"


@dataclass(frozen=True, slots=True)
class Choice:
    """文件决定和可选解码覆盖。"""

    action: Action = Action.AUTO
    encoding: str = ""


@dataclass(frozen=True, slots=True)
class ReviewOptions:
    """一次检查独享的清理开关及按相对路径索引的文件决定。"""

    keep_unmatched: bool = True
    remove_blank_lines: bool = False
    choices: dict[str, Choice] = field(default_factory=dict)


def line_count(text: str) -> int:
    """物理行按换行符统计，末尾单个换行不多算一行。"""
    return text.count("\n") + int(bool(text) and not text.endswith("\n"))


@dataclass(frozen=True, slots=True)
class Entry:
    """原文和候选正文只驻留当前会话，摘要不带源码。"""

    path: str
    language: str
    source: Source
    code: str = field(repr=False)
    issues: tuple[Issue, ...]
    included: bool
    choice: Choice
    rule: dict | None = field(default=None, repr=False)
    empty_kind: EmptyKind | None = None

    @property
    def is_empty_file(self) -> bool:
        """只有原始文件为空才归入空文件筛选，纯注释文件可恢复原文。"""
        return self.empty_kind is not None and self.empty_kind != EmptyKind.AFTER_CLEANUP

    def describe(self) -> dict:
        """生成 JSON 可序列化的文件元数据，行数指候选正文。"""
        return {
            "path": self.path, "language": self.language, "encoding": self.source.encoding,
            "before": line_count(self.source.text), "after": line_count(self.code),
            "included": self.included, "issues": [issue.value for issue in self.issues],
            "action": self.choice.action.value, "encoding_override": self.choice.encoding,
            "empty_kind": self.empty_kind.value if self.empty_kind else None,
        }


@dataclass(frozen=True)
class Manifest:
    """保留有序检查结果，便于导出和原文对照共用同一处理路径。"""

    entries: tuple[Entry, ...]
    rule_version: str

    @cached_property
    def revision(self) -> str:
        """对路径、内容、规则和结果生成校验值，避免核对后悄悄改用另一份源码。"""
        digest = sha256(self.rule_version.encode())
        for item in self.entries:
            digest.update(json.dumps(item.describe(), sort_keys=True).encode())
            digest.update(item.source.digest.encode())
            digest.update(sha256(item.code.encode()).digest())
        return digest.hexdigest()

    @cached_property
    def metrics(self) -> LineMetrics:
        """只对已纳入文件统计一次，版式面板调参时直接复用。"""
        metrics = LineMetrics()
        for item in self.entries:
            if item.included:
                metrics.add(item.path, item.code)
        return metrics

    def blocks(self) -> list[FileBlock]:
        """依原顺序构造已确认的 Word 正文块。"""
        return [FileBlock(e.path, e.code) for e in self.entries if e.included]

    @cached_property
    def empty_files(self) -> int:
        """统计实际读取的空源文件，不包括排除项、读取失败和处理后才变空的项。"""
        return sum(entry.is_empty_file for entry in self.entries)

    def summary(self) -> dict:
        """提供可读文件、实际导出、需核对及跳过计数，绝不包含原文。"""
        included = [e for e in self.entries if e.included]
        return {
            "selected": len(self.entries), "readable": sum(not e.source.issue for e in self.entries),
            "included": len(included), "skipped": len(self.entries) - len(included),
            "flagged": sum(bool(e.issues) for e in self.entries),
            "lines": sum(line_count(e.code) for e in included),
        }

    def describe(self) -> dict:
        """自动化只暴露清单、计数和本次校验值。"""
        return {**self.summary(), "empty_files": self.empty_files, "revision": self.revision,
                "files": [entry.describe() for entry in self.entries]}

    def result(self, output_path: str) -> dict:
        """保持原导出返回字段，未命中语言规则的处理单列。"""
        skipped = [item.path for item in self.entries if not item.included
                   and item.issues != (Issue.UNKNOWN,)]
        return {
            "output_path": output_path, "file_count": sum(e.included for e in self.entries),
            "skipped": skipped,
            "unmatched": [e.path for e in self.entries if Issue.UNKNOWN in e.issues],
        }
