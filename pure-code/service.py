"""
PureCode 插件服务层（对外接口门面）

对框架/其他插件/MCP 暴露导出 API，对插件 UI 提供业务入口。
本层只做编排与委托，业务实现位于 function/ 各模块。
"""

from functools import partial
from pathlib import Path

from utils.logging_tools import LoggerManager

from .function.automation import ExportRequest
from .function.document_options import DocumentOptions
from .function.exclusions import Exclusions
from .function.export_pipeline import ExportPipeline, ProgressCallback
from .function.manifest import Manifest, ReviewOptions
from .function.page_selection import PagePreview, PageRange
from .function.project_scanner import ProjectScanner, ScanResult
from .function.project_store import ProjectStore
from .function.rule_store import RuleStore
from .function.word_preview import WordPreview

MODULE_NAME = "pure-code.service"


class PureCodeService:
    """
    PureCode 服务门面

    组合 RuleStore / ProjectScanner / ExportPipeline 为统一入口。
    框架自动注册时按候选签名 (plugin_id, data_provider) 实例化；
    插件 UI 使用独立实例，按同一 UUID 读取已保存的私有规则。
    """

    def __init__(self, plugin_id: "str | None" = None, data_provider=None) -> None:
        """
        Args:
            plugin_id: 插件 UUID（DataProvider 命名空间隔离依据）
            data_provider: 框架数据提供者，可为 None（规则覆盖降级为内存态）
        """
        logger = LoggerManager()
        plugin_dir = Path(__file__).resolve().parent
        self._rule_store = RuleStore(plugin_dir, data_provider, plugin_id, logger)
        self.projects = ProjectStore(data_provider, plugin_id, logger)
        self._preview = WordPreview(data_provider, plugin_id, logger)
        self._scanner = ProjectScanner(logger)
        self._pipeline = ExportPipeline(self._rule_store, logger=logger)
        self._logger = logger

    # ===== 对外 API（与 information.py 的 service_api 保持同步）=====

    def export_code_document(
        self, project_dir: str, output_path: str, extensions: list[str] | None = None,
        remove_blank_lines: bool = False, *, preflight_only: bool = False,
        options: dict | None = None, revision: str = "",
    ) -> dict:
        """按扫描结果检查或生成 Word。保留前四个参数和旧导出结果。

        preflight_only 返回不含源码的清单、估算和 revision，可把 output_path 设为空串。
        empty_files 统计空源文件，files[].empty_kind 区分零字节、仅 BOM、仅空白及处理后无正文。
        options 控制相对路径、排除、取舍、编码与版式。revision 可用于约束正式导出的内容。
        配置或清单无效、输出冲突抛出 ValueError，存储和磁盘错误原样上抛。
        """
        request = ExportRequest.prepare(self._scanner, project_dir, extensions, remove_blank_lines, options)
        return request.execute(self._pipeline, output_path, preflight_only, revision)

    def list_supported_languages(self) -> list[dict]:
        """
        列出当前生效的语言注释规则（内置 ∪ 用户覆盖）

        Returns:
            规则 dict 列表（字段见 function/models.py，含 builtin 标记）

        Raises:
            RuleStorageError: 无法读取已保存的语言规则
        """
        return self._rule_store.effective_rules()

    # ===== 插件内部入口（UI 层经 entrance 调用）=====

    def scan_project(self, project_dir: "str | Path") -> ScanResult:
        """扫描项目目录（扩展名统计 + 默认顺序文件列表）"""
        result = self._scanner.scan(project_dir, track_changes=True)
        self.refresh_recognized(result)
        return result

    def refresh_recognized(self, scan: ScanResult) -> None:
        """按最新规则刷新已扫描类型，不重新遍历磁盘。读取失败保留原值并上抛 RuleStorageError。"""
        rules = self._rule_store.snapshot()
        scan.recognized = {ext for ext in scan.extension_counts if rules.rule_for_extension(ext)}

    def filter_files(self, files: list[str], extensions: set[str], patterns: tuple[str, ...] = ()) -> list[str]:
        """按文件类型和当前项目排除条件过滤，保持原始顺序。"""
        selected = self._scanner.filter_by_extensions(files, extensions)
        return Exclusions(patterns).remaining(selected) if patterns else selected

    def review_files(self, root: str | Path, ordered_files: list[str], options: ReviewOptions,
                     progress: ProgressCallback | None = None) -> Manifest:
        """检查已选文件并返回仅用于本次会话的正文，规则读取失败时上抛。"""
        report = self._pipeline.inspect(root, ordered_files, options, progress)
        # 在工作线程计算校验值，避免用户点击导出时对整批文本编码。
        _ = report.revision, report.metrics
        return report

    def run_export(
        self,
        root: "str | Path",
        ordered_files: list[str],
        output_path: "str | Path",
        keep_unmatched: bool = True,
        progress: "ProgressCallback | None" = None,
        remove_blank_lines: bool = False, *, options: ReviewOptions | None = None,
        revision: str = "", document: DocumentOptions | None = None,
    ) -> dict:
        """按指定文件顺序执行导出流水线（UI 后台任务入口）"""
        return self._pipeline.run(
            root, ordered_files, output_path, keep_unmatched, progress,
            remove_blank_lines, options=options, revision=revision, require_content=True, document=document)

    def preview_document(self, root: str | Path, files: list[str], options: ReviewOptions,
                         revision: str, document: DocumentOptions) -> PagePreview:
        """重新核对正文并调用本机 Word 分页；生成过程不更改上次输出。"""
        generate = partial(self.run_export, root, files, options=options, revision=revision, document=document)
        return self._preview.render(generate)

    def save_pages(self, preview: PagePreview, root: str | Path, files: list[str], output: str,
                   selection: PageRange) -> dict:
        """将刚刚核对过的固定页面另存为 PDF，返回输出路径、选取页数和完整页数。"""
        return preview.save(root, files, output, selection, self._logger)

    def get_rule_store(self) -> RuleStore:
        """获取语言规则存储（语言设置界面读写规则的入口）"""
        return self._rule_store
