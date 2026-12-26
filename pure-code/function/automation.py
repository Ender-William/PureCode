"""把插件和 MCP 的 JSON 参数解析成工作区使用的文件顺序、决定和版式。"""

import ntpath
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Callable

from .document_options import DocumentOptions
from .exclusions import normalize_patterns
from .export_pipeline import REVIEW_CHANGED, ExportPipeline
from .file_order import ordered_selection
from .manifest import Action, Choice, ReviewOptions
from .output_guard import OutputTarget
from .project_scanner import ProjectScanner
from .source_reader import MANUAL_ENCODINGS

OPTION_KEYS = frozenset({"exclude_patterns", "include_files", "file_order", "file_actions",
                         "encodings", "keep_unmatched", "document"})
INVALID_OPTIONS = "自动化选项格式不正确，请检查字段名、值类型、文件处理方式或编码。"
INVALID_PATHS = "请使用扫描筛选范围内不重复的项目相对路径。"
EMPTY_OUTPUT = "导出需要指定 Word 输出路径。仅检查时可传入空字符串。"


def _boolean(value: object) -> bool:
    if not isinstance(value, bool):
        raise ValueError(INVALID_OPTIONS)
    return value


def _options(value: dict | None) -> dict:
    if value is None:
        return {}
    if not isinstance(value, dict) or set(value) - OPTION_KEYS:
        raise ValueError(INVALID_OPTIONS)
    return value


def _encoding(value: str) -> str:
    if not isinstance(value, str) or value not in MANUAL_ENCODINGS:
        raise ValueError(INVALID_OPTIONS)
    return value


class _Paths:
    """只允许引用本次扫描结果，大小写和分隔符归一后仍使用磁盘上的原始路径。"""

    def __init__(self, files: list[str]) -> None:
        self._index = {ntpath.normcase(path): path for path in files}

    def resolve(self, value: str) -> str:
        """原样规范大小写与分隔符，不通过路径折叠接受上级路径、绝对路径或流名。"""
        name = self._index.get(ntpath.normcase(value)) if isinstance(value, str) else None
        if name is None:
            raise ValueError(INVALID_PATHS)
        return name

    def names(self, values: list[str]) -> list[str]:
        """解析文件列表，不允许别名造成重复导出。"""
        if not isinstance(values, list):
            raise ValueError(INVALID_PATHS)
        names = [self.resolve(path) for path in values]
        if len(names) != len(set(names)):
            raise ValueError(INVALID_PATHS)
        return names

    def mapping(self, values: dict, convert: Callable) -> dict:
        """将路径键的参数对象解析到精确文件名。"""
        if not isinstance(values, dict):
            raise ValueError(INVALID_OPTIONS)
        result = {}
        for path, raw in values.items():
            name = self.resolve(path)
            if name in result:
                raise ValueError(INVALID_PATHS)
            if not isinstance(raw, str):
                raise ValueError(INVALID_OPTIONS)
            result[name] = convert(raw)
        return result

    def choices(self, opts: dict) -> dict[str, Choice]:
        """逐文件处理方式和解码覆盖可以单独传入或组合。"""
        actions = self.mapping(opts.get("file_actions", {}), Action)
        encodings = self.mapping(opts.get("encodings", {}), _encoding)
        return {path: Choice(actions.get(path, Action.AUTO), encodings.get(path, ""))
                for path in actions.keys() | encodings.keys()}


def _select(scanner: ProjectScanner, root: Path, extensions: list[str] | None, opts: dict) -> list[str]:
    """先按目录模式剪枝，后匹配扩展名和指定文件，输出顺序单独由 file_order 控制。"""
    patterns = normalize_patterns(opts.get("exclude_patterns", []))
    files = scanner.scan(root, exclude_patterns=patterns).files
    if extensions is not None:
        if not isinstance(extensions, (list, tuple, set)) or any(not isinstance(ext, str) for ext in extensions):
            raise ValueError(INVALID_OPTIONS)
        files = scanner.filter_by_extensions(files, set(extensions))
    if "include_files" in opts:
        chosen = set(_Paths(files).names(opts["include_files"]))
        files = [path for path in files if path in chosen]
    return files


@dataclass(frozen=True, slots=True)
class ExportRequest:
    """自动化调用的单次快照，不读写 UI 的项目记忆或跨调用缓存。"""

    root: Path
    files: list[str]
    options: ReviewOptions
    document: DocumentOptions

    @classmethod
    def prepare(cls, scanner: ProjectScanner, project_dir: str | Path, extensions: list[str] | None,
                remove_blank_lines: bool, options: dict | None) -> "ExportRequest":
        """解析参数。无效目录、扩展名、未知选项或不在扫描范围的路径会使本次操作中止。"""
        if not isinstance(project_dir, (str, Path)) or not str(project_dir).strip():
            raise NotADirectoryError("未指定项目目录")
        opts = _options(options)
        root = Path(project_dir)
        keep = _boolean(opts.get("keep_unmatched", True))
        blank = _boolean(remove_blank_lines)
        document = DocumentOptions.parse(opts.get("document"))
        files = _select(scanner, root, extensions, opts)
        index = _Paths(files)
        order = index.names(opts.get("file_order", []))
        decisions = ReviewOptions(keep, blank, index.choices(opts))
        return cls(root, ordered_selection(files, order), decisions, document)

    def execute(self, pipeline: ExportPipeline, output_path: str | Path,
                preflight_only: bool, revision: str) -> dict:
        """仅检查时返回无正文的清单，正式执行时保持原四个返回字段。"""
        if not isinstance(output_path, (str, Path)) or not isinstance(revision, str):
            raise ValueError(INVALID_OPTIONS)
        if _boolean(preflight_only):
            if output_path:
                OutputTarget.inspect(output_path).check_inputs(self.root, self.files)
            return self._review(pipeline, revision)
        if not str(output_path).strip():
            raise ValueError(EMPTY_OUTPUT)
        return pipeline.run(self.root, self.files, output_path, options=self.options,
                            revision=revision, require_content=True, document=self.document)

    def _review(self, pipeline: ExportPipeline, revision: str) -> dict:
        """检查和导出使用同一份判断规则，版式估算只返回数字和有折行风险的位置。"""
        report = pipeline.inspect(self.root, self.files, self.options)
        if revision and revision != report.revision:
            raise ValueError(REVIEW_CHANGED)
        layout = report.metrics.estimate(self.document)
        estimate = asdict(layout)
        estimate["examples"] = [{"path": path, "line": number} for path, number in layout.examples]
        return {**report.describe(), "estimate": estimate}
