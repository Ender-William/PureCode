"""
PureCode 导出流水线

编排「读文件 → 编码回退解码 → 按规则去注释 →（可选）移除空行 →
组装文件块 → 写 docx」全过程。纯业务层，不依赖 PySide6；
进度经回调上报，线程封送由调用方负责。
"""

from pathlib import Path
from typing import Callable

from utils.i_logger import ILogger

from .comment_stripper import CommentStripper
from .document_exporter import DocxExporter, FileBlock
from .document_options import DocumentOptions
from .manifest import Manifest, ReviewOptions
from .operation import checkpoint
from .output_guard import OutputConflictError, OutputTarget
from .preflight import Preflight
from .rule_store import RuleStore
from .source_reader import Source, read_source

MODULE_NAME = "pure-code.export_pipeline"
ProgressCallback = Callable[[str, int, int], None]
REVIEW_CHANGED = "文件或语言规则已变化，请重新检查后再导出。"
NO_CONTENT = "没有可导出的正文，请检查筛选、文件编码及处理方式。"


class ExportPipeline:
    """
    导出流水线

    对有序文件相对路径列表依次处理并生成 docx；单文件失败（读取/编码）
    跳过并记日志，不中断整体导出；全程只读源文件，不做任何写回。
    """

    def __init__(
        self,
        rule_store: RuleStore,
        stripper: "CommentStripper | None" = None,
        exporter: "DocxExporter | None" = None,
        logger: "ILogger | None" = None,
    ) -> None:
        """
        Args:
            rule_store: 语言规则存储（按扩展名取生效规则）
            stripper: 去注释引擎，None 时内部创建
            exporter: docx 导出器，None 时内部创建
            logger: 框架日志器，可为 None（静默降级）
        """
        self._rule_store = rule_store
        self._stripper = stripper or CommentStripper()
        self._exporter = exporter or DocxExporter(logger=logger)
        self._logger = logger

    def inspect(self, root: str | Path, files: list[str], options: ReviewOptions,
                progress: ProgressCallback | None = None) -> Manifest:
        """返回有序检查结果，读取规则失败抛出 RuleStorageError。"""
        rules = self._rule_store.snapshot()
        builder = Preflight(rules, self._stripper, options, self._read_file, self._logger)
        report = builder.inspect(Path(root), files,
                                 lambda *args: self._report_progress(progress, *args))
        self._report_progress(progress, "", len(files), len(files))
        checkpoint()
        return report

    def run(
        self, root: str | Path, ordered_files: list[str], output_path: str | Path,
        keep_unmatched: bool = True, progress: ProgressCallback | None = None,
        remove_blank_lines: bool = False, *, options: ReviewOptions | None = None,
        revision: str = "", require_content: bool = False, document: DocumentOptions | None = None,
    ) -> dict:
        """检查后写入有序清单，路径冲突、检查失效或强制正文为空时中止。"""
        project = Path(root)
        target = self._prepare_output(project, ordered_files, output_path)
        choices = options or ReviewOptions(keep_unmatched, remove_blank_lines)
        report = self.inspect(project, ordered_files, choices, progress)
        if revision and revision != report.revision:
            raise ValueError(REVIEW_CHANGED)
        blocks = report.blocks()
        if require_content and not blocks and target.original is None:
            raise ValueError(NO_CONTENT)
        self._write_document(target, project.name, blocks, progress, document)
        return report.result(str(output_path))

    @staticmethod
    def _read_file(root: Path, relative: str, encoding: str, budget: int) -> Source:
        """为检查器注入只读文件入口。"""
        return read_source(root, relative, encoding, budget)

    def _prepare_output(
        self, root: Path, files: list[str], output_path: str | Path,
    ) -> OutputTarget:
        """在读取源码前检查输出，保留目标上下文供无界面调用排查。"""
        try:
            target = OutputTarget.inspect(output_path)
            target.check_inputs(root, files)
            return target
        except (OutputConflictError, OSError) as exc:
            if self._logger is not None:
                self._logger.error(MODULE_NAME, f"导出目标检查失败：{output_path}（{exc}）")
            raise

    def _write_document(
        self, target: OutputTarget, project_name: str, blocks: list[FileBlock],
        progress: ProgressCallback | None, options: DocumentOptions | None,
    ) -> None:
        """写文档阶段按已收集的文件块数报告进度，current 为空串。"""
        try:
            target.check_unchanged()
            self._exporter.write(target.path, project_name, blocks,
                                 progress=self._write_progress_hook(progress), options=options, target=target)
        except (OutputConflictError, OSError) as exc:
            if self._logger is not None:
                self._logger.error(MODULE_NAME, f"导出文档失败：{target.path}（{exc}）")
            raise
        self._report_progress(progress, "", len(blocks), len(blocks))

    def _write_progress_hook(
        self, progress: "ProgressCallback | None"
    ) -> "Callable[[int, int], None] | None":
        """把写入阶段的 (块索引, 总数) 回调适配为统一进度回调（current 空串标识写文档阶段）"""
        if progress is None:
            return None

        def _hook(index: int, total: int) -> None:
            self._report_progress(progress, "", index, total)

        return _hook

    def _report_progress(
        self, progress: "ProgressCallback | None", current: str, done: int, total: int
    ) -> None:
        """上报进度（回调异常不影响导出主流程）"""
        if progress is None:
            return
        try:
            progress(current, done, total)
        except Exception as exc:  # 回调属调用方代码，隔离其异常
            self._log_warning(f"进度回调执行异常: {exc}")

    def _log_warning(self, message: str) -> None:
        """记录 WARNING 日志（logger 缺失时静默降级）"""
        if self._logger is not None:
            self._logger.warning(MODULE_NAME, message)
