"""
PureCode 主界面

起始页、项目导航与左右分栏，按扫描、检查、导出状态切换可用操作。
业务逻辑委托 PureCodeService，耗时任务经框架后台任务系统执行，
工作线程回调一律经 run_in_ui_thread 封送回 UI 线程。
"""

from enum import Enum, auto
from functools import partial
from pathlib import Path
from typing import Callable

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QSplitter,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid as _is_cpp_alive

from InstructionX_UIKit import T, ThemeManager
from InstructionX_UIKit.components import Dialog, Message

from core.i18n import get_language_manager
from core.interfaces import PluginServices, TaskStatus
from core.task.cancellation import TaskCancelled
from utils.thread_utils import run_in_ui_thread

from ..function.export_pipeline import NO_CONTENT, REVIEW_CHANGED
from ..function.file_order import ordered_selection
from ..function.output_guard import INVALID_PACKAGE, OutputConflictError
from ..function.page_selection import INVALID_PDF, PagePreview
from ..function.project_plan import ProjectPlan
from ..function.rule_store import RuleStorageError
from ..function.word_preview import WORD_UNAVAILABLE
from ..service import PureCodeService
from .delivery import Delivery
from .file_tree_panel import FileTreePanel
from .file_type_dialog import FileTypeDialog
from .jobs import Job, ProgressBatch, percentage
from .language_dialog import LanguageDialog
from .overview import ProjectHeader, Welcome
from .project_memory import ProjectMemory
from .review_session import ReviewSession
from .settings_panel import SettingsPanel
from .sort_dialog import SortDialog

# ===== 布局常量 =====
TREE_PANEL_INITIAL_WIDTH = 265
TREE_PANEL_MIN_WIDTH = 208
RIGHT_PANEL_MIN_WIDTH = 360

# ===== 任务与文件名常量 =====
MODULE_NAME = "pure-code.main_widget"
EXPORT_NAME_TEMPLATE = "{name}_code.docx"
TASK_NAME_SCAN = "pure-code-scan"
TASK_NAME_REVIEW = "pure-code-review"
TASK_NAME_EXPORT = "pure-code-export"
TASK_NAME_PREVIEW = "pure-code-preview"
TASK_NAME_PDF = "pure-code-pdf"
OUTPUT_TASKS = (TASK_NAME_EXPORT, TASK_NAME_PREVIEW, TASK_NAME_PDF)


class _UiState(Enum):
    """主界面状态枚举"""

    IDLE = auto()       # 未选目录（或粗选取消）
    SCANNING = auto()   # 目录扫描中
    READY = auto()      # 文件树已就绪
    CANCELLING = auto()
    CHECKING = auto()   # 生成清单中
    EXPORTING = auto()  # 导出任务执行中


# 状态机转换表：各工具栏动作在哪些状态下可用
_ACTION_STATES = {
    "select_dir": {_UiState.IDLE, _UiState.READY},
    "sort_files": {_UiState.READY},
    "language_settings": {_UiState.IDLE, _UiState.READY},
    "start_export": {_UiState.READY},
}


class PureCodeMainWidget(QWidget):
    """PureCode 主界面控件（状态机驱动工具栏动作可用性）"""

    def __init__(
        self, services: PluginServices | None, service: PureCodeService,
        plugin_id: str | None, parent: QWidget | None = None,
    ) -> None:
        """绑定框架服务、插件业务门面与插件 UUID，构建工作区的主控件。"""
        super().__init__(parent)
        self._services = services
        self._service = service
        self._plugin_id = plugin_id
        self._i18n = services.localization if services else None
        self._logger = services.logger if services else None
        self._init_view()

    def _init_view(self) -> None:
        """初始化项目状态及视图，连接动作并应用当前插件语言。"""
        self._state = _UiState.IDLE
        self._project_root: "str | None" = None
        self._custom_order: "list[str] | None" = None
        self._job = None
        self._scan = None
        self._extensions = set()
        self._write_phase_logged = False
        self._actions: dict[str, QAction] = {}
        self._tree_panel = FileTreePanel(self._tr, self)
        self._settings_panel = SettingsPanel(self._tr, self)
        self._review = ReviewSession(self._settings_panel, self._tr, self)
        self._build_ui()
        self._setup_memory()
        self._connect_signals()
        self._theme()
        self._retranslate_ui()
        self._apply_state()

    # ===== 视图组装 =====

    def _build_ui(self) -> None:
        """项目导航常驻，首次使用和文件工作区共享同一组命令。"""
        self.setObjectName("PureCodeWorkspace")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        layout = QVBoxLayout(self)
        margin = T("layout.page.pad")
        layout.setContentsMargins(margin, margin, margin, margin)
        layout.setSpacing(T("layout.gutter"))
        self._build_actions()
        self._header = ProjectHeader(self._tr, self._actions, self)
        self._header.cancel.clicked.connect(self._cancel)
        layout.addWidget(self._header)
        self._welcome = Welcome(self._tr, self._actions["select_dir"], self)
        self._pages = QStackedWidget(self)
        self._pages.addWidget(self._welcome)
        self._pages.addWidget(self._build_splitter())
        layout.addWidget(self._pages, 1)

    def _setup_memory(self) -> None:
        """与可用的私有存储关联，合并编辑产生的保存请求。"""
        self._memory = ProjectMemory(self._tr, getattr(self._service, "projects", None),
                                     self._snapshot, self._apply_plan, self)
        self._delivery = Delivery(self._tr, self._logger, self._memory, self._review, self)
        self._settings_panel.template.clicked.connect(self._delivery.configure)
        self._settings_panel.preview.clicked.connect(self._preview_pages)
        self._settings_panel.body_layout().addWidget(self._delivery.result)
        self._header.plans.clicked.connect(self._memory.manage)
        self._welcome.resume.clicked.connect(lambda: self._start_scan(self._memory.last))
        self._settings_panel.options_changed.connect(self._memory.schedule)
        self._review.requested.connect(self._memory.schedule)

    def _snapshot(self) -> ProjectPlan:
        """将当前控件值打包成项目方案，不包含清单正文。"""
        return ProjectPlan(self._scan.stamps, tuple(sorted(self._extensions)),
                           tuple(self._tree_panel.checked_files()), tuple(self._custom_order or ()),
                           self._review.options(), self._memory.output, self._memory.document,
                           self._memory.patterns)

    def _apply_plan(self, scan, plan: ProjectPlan) -> None:
        self._load_project(scan, set(plan.extensions), plan)
        self._settings_panel.record("project", "restored", count=self._tree_panel.checked_count())

    def flush_project(self) -> None:
        """卸载时提交最后一次仍待合并的用户选择。"""
        self._tree_panel.flush()
        self._memory.flush()

    def _build_actions(self) -> None:
        """让起始页与项目页共同跟随状态机。"""
        slots = {
            "select_dir": self._on_select_dir, "sort_files": self._on_sort_files,
            "language_settings": self._on_language_settings, "start_export": self._on_start_export,
        }
        for key, slot in slots.items():
            action = QAction("", self)
            action.triggered.connect(slot)
            self._actions[key] = action
        self._tree_panel.order.bind(self._actions["sort_files"])

    def _build_splitter(self) -> QSplitter:
        """左右分栏：左文件树（初始固定宽度、向左吸附），右设置与日志"""
        splitter = QSplitter(Qt.Orientation.Horizontal, self)
        self._tree_panel.setMinimumWidth(TREE_PANEL_MIN_WIDTH)
        self._settings_panel.setMinimumWidth(RIGHT_PANEL_MIN_WIDTH)
        splitter.addWidget(self._tree_panel)
        splitter.addWidget(self._settings_panel)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([TREE_PANEL_INITIAL_WIDTH, RIGHT_PANEL_MIN_WIDTH])
        splitter.setObjectName("PureCodeSplit")
        splitter.setChildrenCollapsible(False)
        splitter.setHandleWidth(T("layout.gutter"))
        return splitter

    def _theme(self) -> None:
        """仅设置插件画布和拖动分隔线，不覆盖 UIKit 控件主题。"""
        self.setStyleSheet(
            f"QWidget#PureCodeWorkspace {{background:{T('color.bg.canvas')};}}"
            "QSplitter#PureCodeSplit::handle {background:transparent;}"
            f"QSplitter#PureCodeSplit::handle:hover {{background:{T('color.border')};}}")

    def _connect_signals(self) -> None:
        """连接树勾选统计与框架语言切换信号"""
        ThemeManager.instance().theme_changed.connect(self._theme)
        self._tree_panel.checked_changed.connect(self._selection_changed)
        self._tree_panel.filter.clicked.connect(self._refilter_project)
        self._review.requested.connect(self._start_review)
        self._settings_panel.review.decisions.locate.connect(self._tree_panel.locate)
        language_manager = get_language_manager()
        language_manager.language_changed.connect(self._retranslate_ui)
        language_manager.plugin_language_changed.connect(
            self._on_plugin_language_changed)

    # ===== 工具栏槽函数（仅分发，业务在下方私有方法） =====

    def _on_select_dir(self) -> None:
        """选择项目目录"""
        directory = QFileDialog.getExistingDirectory(
            self, self._tr("toolbar", "select_dir"))
        if directory:
            self._start_scan(directory)

    def _on_sort_files(self) -> None:
        """调整文件顺序"""
        self._tree_panel.flush()
        self._open_sort_dialog(self._ordered_checked_files())

    def _open_sort_dialog(self, current_files: list[str]) -> None:
        """打开排序对话框：以当前导出顺序展示，确认后保存自定义顺序"""
        if not current_files:
            Message.warning(self, self._tr("export", "no_selection"))
            return
        default_files = self._tree_panel.checked_files()
        dialog = SortDialog(self._tr, current_files, default_files, self)
        try:
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return
            self._custom_order = dialog.ordered_files()
            self._review.invalidate()
            self._memory.schedule()
        finally:
            dialog.deleteLater()
        self._settings_panel.record("task", "order_applied", count=len(self._custom_order))

    def _on_language_settings(self) -> None:
        """语言设置"""
        self._open_language_dialog()

    def _open_language_dialog(self) -> None:
        """打开语言设置对话框（规则读写经服务持有的 RuleStore）"""
        try:
            dialog = LanguageDialog(self._tr, self._service.get_rule_store(), self)
        except RuleStorageError:
            Message.error(self, self._tr("language", "storage_error"))
            return
        dialog.rules_changed.connect(self._review.invalidate)
        try:
            dialog.exec()
        finally:
            dialog.deleteLater()

    def _on_start_export(self) -> None:
        """开始导出"""
        self._tree_panel.flush()
        self._start_export_flow(self._ordered_checked_files())

    # ===== 扫描流程 =====

    def _start_scan(self, directory: str) -> None:
        """进入扫描态并提交后台扫描任务"""
        self.flush_project()
        self._set_state(_UiState.SCANNING)
        self._settings_panel.clear_log()
        self._settings_panel.record("task", "scanning")
        self._submit_task(TASK_NAME_SCAN, self._service.scan_project,
                          self._on_scan_finished, args=(directory,))

    def _on_scan_finished(self, _task_id, status, result, error) -> None:
        """扫描任务回调（工作线程）：封送至 UI 线程处理"""
        run_in_ui_thread(self._handle_scan_result, status, result, error)

    def _handle_scan_result(self, status, result, error) -> None:
        """扫描结果处理（UI 线程）"""
        if not _is_cpp_alive(self):
            return
        if self._cancelled(status, error):
            return
        if status != TaskStatus.COMPLETED or result is None:
            self._restore_project_state()
            self._report_scan_error(error)
            return
        self._after_scan(result)

    def _after_scan(self, scan) -> None:
        """扫描成功：空项目直接提示；否则弹文件类型粗选对话框"""
        if not scan.files:
            self._restore_project_state()
            self._show_info(self._tr("file_type", "title"), self._tr("file_type", "empty"))
            return
        fresh = partial(self._choose_types, scan, scan.recognized or set(scan.extension_counts))
        self._memory.restore(scan, fresh, self._restore_project_state)

    def _refilter_project(self) -> None:
        """应用新保存的语言规则，保留当前类型选择直到用户确认。"""
        if self._scan is None:
            return
        try:
            self._service.refresh_recognized(self._scan)
        except RuleStorageError:
            Message.error(self, self._tr("language", "storage_error"))
            return
        self._choose_types(self._scan, self._extensions, self._memory.patterns)

    def _choose_types(self, scan, selected: set[str], patterns: tuple[str, ...] = ()) -> None:
        """先确认有效类型，取消或清空时不替换原项目。"""
        dialog = FileTypeDialog(self._tr, scan.extension_counts, self,
                                recognized=scan.recognized, selected=selected,
                                files=scan.files, patterns=patterns)
        try:
            if dialog.exec() == QDialog.DialogCode.Accepted and dialog.selected_extensions():
                self._load_project(scan, dialog.selected_extensions(), patterns=dialog.selected_patterns())
            else:
                self._restore_project_state()
        finally:
            dialog.deleteLater()

    def _restore_project_state(self) -> None:
        """新目录尚未确认时，保留原项目的文件树、勾选和排序。"""
        if self._state == _UiState.SCANNING:
            self._settings_panel.reset_progress()
        self._set_state(_UiState.READY if self._project_root else _UiState.IDLE)

    def _load_project(self, scan, selected_extensions: set[str], plan: ProjectPlan | None = None,
                      *, patterns: tuple[str, ...] = ()) -> None:
        """应用项目或已确认的方案，重筛时保留交集文件的勾选。"""
        patterns = plan.patterns if plan else patterns
        files = self._service.filter_files(scan.files, selected_extensions, patterns)
        zero_bytes = None if self._scan is scan else scan.zero_byte_paths
        refilter = self._scan is scan and plan is None
        checked = self._tree_panel.refiltered(files) if refilter else self._bind_project(scan, plan)
        self._memory.patterns = patterns
        self._project_root = scan.root
        self._scan = scan
        self._extensions = selected_extensions
        self._settings_panel.reset_progress()
        self._tree_panel.load_files(files, checked, refilter=refilter, zero_bytes=zero_bytes)
        self._set_state(_UiState.READY)
        self._settings_panel.record("task", "scan_done", total=len(scan.files), loaded=len(files))

    def _bind_project(self, scan, plan: ProjectPlan | None) -> set[str] | None:
        self._memory.start(scan, plan)
        self._delivery.start(scan.root)
        self._review.reset()
        self._custom_order = list(plan.order) if plan else None
        if plan:
            self._review.choices = dict(plan.options.choices)
            self._settings_panel.set_options(plan.options.keep_unmatched, plan.options.remove_blank_lines)
            return set(plan.checked)
        self._settings_panel.set_options(True, True)
        return None

    def _report_scan_error(self, error) -> None:
        """扫描失败：日志 + 弹窗双通道告知"""
        self._settings_panel.record("task", "scan_failed", error=str(error))
        if self._logger is not None:
            self._logger.error(MODULE_NAME, f"目录扫描失败: {error}")
        self._show_info(self._tr("task", "scan_failed_title"),
                        self._tr("task", "scan_failed", error=error))

    # ===== 检查与导出 =====

    def _selection_changed(self) -> None:
        self._review.invalidate()
        self._memory.schedule()
        self._apply_state()

    def _start_review(self, continuation: Callable | None = None) -> None:
        """提交检查，冻结当前选择和处理选项。"""
        self._tree_panel.flush()
        files = self._ordered_checked_files()
        if not files:
            Message.warning(self, self._tr("export", "no_selection"))
            return
        self._set_state(_UiState.CHECKING)
        self._write_phase_logged = False
        self._settings_panel.begin_progress()
        self._settings_panel.record("workspace", "working")
        self._submit_task(TASK_NAME_REVIEW, self._service.review_files,
                          partial(self._review_finished, continuation),
                          (self._project_root, files, self._review.options(),
                           ProgressBatch(self._on_export_progress)))

    def _review_finished(self, continuation, _task_id, status, result, error) -> None:
        """工作线程只转发结果。"""
        run_in_ui_thread(self._show_review, continuation, status, result, error)

    def _show_review(self, continuation, status, result, error) -> None:
        """展示清单，有风险时等待用户明确确认。"""
        if not _is_cpp_alive(self):
            return
        if self._cancelled(status, error):
            return
        self._set_state(_UiState.READY)
        if status != TaskStatus.COMPLETED or result is None:
            self._review.invalidate()
            self._report_export_failure(error)
            return
        self._tree_panel.apply_review(result)
        if self._review.show(result, bool(continuation)) and continuation:
            continuation()

    def _start_export_flow(self, files: list[str]) -> None:
        """先检查再询问输出文件名；没有有效正文时不弹出保存窗口。"""
        if not files:
            Message.warning(self, self._tr("export", "no_selection"))
            return
        if self._review.report is None:
            self._start_review(self._on_start_export)
            return
        if not self._review.report.summary()["included"]:
            self._review.warn_no_content()
            return
        output_path = self._ask_output_path()
        if output_path:
            self._begin_export(files, output_path)

    def _preview_pages(self) -> None:
        """与普通导出共用同一检查。风险项首次出现时暂停，等待用户再次点击。"""
        self._tree_panel.flush()
        report = self._review.report
        if report is None:
            self._start_review(self._preview_pages)
            return
        if not report.summary()["included"]:
            self._review.warn_no_content()
            return
        self._set_state(_UiState.EXPORTING)
        self._settings_panel.waiting("loading")
        self._submit_task(TASK_NAME_PREVIEW, self._service.preview_document, self._on_export_finished,
                          (self._project_root, self._ordered_checked_files(), self._review.options(),
                           report.revision, self._delivery.current()))

    def _choose_pages(self, proof: PagePreview) -> None:
        """分页结果限定在当前预览，用户确认保存后再提交后台选页任务。"""
        self._settings_panel.record("page", "summary", pages=proof.total)
        try:
            choice = self._delivery.choose_pages(proof)
        except OSError as exc:
            self._report_export_failure(exc)
            return
        if choice is None:
            return
        self._set_state(_UiState.EXPORTING)
        self._delivery.result.hide()
        self._settings_panel.waiting("saving")
        self._submit_task(TASK_NAME_PDF, self._service.save_pages, self._on_export_finished,
                          (proof, self._project_root, self._ordered_checked_files(), *choice))

    def _ask_output_path(self) -> "str | None":
        """保存对话框：预填 {项目名}_code.docx"""
        project_name = Path(self._project_root).name
        default_name = self._memory.output or EXPORT_NAME_TEMPLATE.format(name=project_name)
        path, _filter = QFileDialog.getSaveFileName(
            self, self._tr("export", "save_title"), default_name,
            self._tr("export", "file_filter"))
        return path or None

    def _begin_export(self, files: list[str], output_path: str) -> None:
        """进入导出态并提交后台导出任务"""
        self._set_state(_UiState.EXPORTING)
        self._write_phase_logged = False
        self._settings_panel.begin_progress()
        self._delivery.result.hide()
        self._settings_panel.record("task", "exporting")
        self._submit_task(
            TASK_NAME_EXPORT, partial(self._service.run_export, options=self._review.options(),
                                      document=self._delivery.current(),
                                      revision=self._review.report.revision if self._review.report else ""),
            self._on_export_finished,
            args=(self._project_root, files, output_path,
                  self._settings_panel.is_keep_unmatched(),
                  ProgressBatch(self._on_export_progress),
                  self._settings_panel.is_remove_blank_lines()))

    def _on_export_progress(self, current: str, done: int, total: int) -> None:
        """导出进度回调（工作线程）：封送至 UI 线程更新进度条与日志"""
        run_in_ui_thread(self._handle_export_progress, current, done, total)

    def _handle_export_progress(self, current: str, done: int, total: int) -> None:
        """原回调以空路径标识切换阶段，进度在写盘成功时才满格。"""
        if not _is_cpp_alive(self) or self._state not in {_UiState.CHECKING, _UiState.EXPORTING}:
            return
        if not current and done < total and not self._write_phase_logged:
            self._write_phase_logged = True
            self._settings_panel.record("task", "writing_docx")
        value = percentage(current, done, total, self._write_phase_logged, self._state == _UiState.CHECKING)
        self._settings_panel.set_progress(value, 100)
        if current:
            self._settings_panel.record("task", "progress_item", done=done + 1, total=total, file=current)

    def _on_export_finished(self, _task_id, status, result, error) -> None:
        """导出任务回调（工作线程）：封送至 UI 线程处理"""
        run_in_ui_thread(self._handle_export_result, status, result, error)

    def _handle_export_result(self, status, result, error) -> None:
        """导出结果处理（UI 线程）"""
        if not _is_cpp_alive(self):
            return
        if self._cancelled(status, error):
            return
        self._set_state(_UiState.READY)
        success = status == TaskStatus.COMPLETED and result is not None
        self._settings_panel.finish_progress(success)
        if success and isinstance(result, PagePreview):
            self._choose_pages(result)
            return
        if success:
            self._report_export_success(result)
            return
        if str(error) == REVIEW_CHANGED:
            self._review.invalidate()
        self._report_export_failure(error)

    def _report_export_success(self, result: dict) -> None:
        """导出成功：记录跳过/无规则清单 + 完成日志 + 弹窗告知"""
        self._delivery.result.saved(result["output_path"])
        if "pages" in result:
            text = self._tr("page", "success", pages=result["pages"], path=result["output_path"])
            self._settings_panel.append_log(text)
            self._settings_panel.set_status("page", "ready", pages=result["pages"])
            self._show_info(self._tr("export", "done_title"), text)
            return
        self._memory.output_saved(result["output_path"])
        lines = [self._tr("task", "skipped_item", file=path) for path in result.get("skipped", [])]
        lines += [self._tr("task", "unmatched_item", file=path) for path in result.get("unmatched", [])]
        lines.append(self._tr("task", "export_done", count=result["file_count"], path=result["output_path"]))
        self._settings_panel.append_log("\n".join(lines))
        self._settings_panel.set_status("task", "ready", count=result["file_count"])
        self._show_info(self._tr("export", "done_title"), self._tr(
            "export", "done_msg", count=result["file_count"],
            path=result["output_path"]))

    def _report_export_failure(self, error) -> None:
        """导出失败：日志 + 弹窗双通道告知"""
        reason = self._export_recovery_message(str(error))
        self._settings_panel.append_log(self._tr("task", "export_failed", error=reason or error))
        self._settings_panel.set_status("export", "fail_title")
        if self._logger is not None:
            self._logger.error(MODULE_NAME, f"导出任务失败: {error}")
        self._show_info(self._tr("export", "fail_title"),
                        reason or self._tr("export", "fail_msg", error=error))

    def _export_recovery_message(self, error: str) -> str | None:
        """框架后台任务只传回异常文本，按服务的错误常量给出本地化操作建议。"""
        if error in RuleStorageError.MESSAGES:
            return self._tr("language", "storage_error")
        keys = {
            OutputConflictError.SOURCE: "input_conflict",
            OutputConflictError.TARGET: "unsafe_target",
            OutputConflictError.CHANGED: "target_changed",
            OutputConflictError.EMPTY: "empty_overwrite",
            INVALID_PACKAGE: "invalid_package", INVALID_PDF: "invalid_pdf",
            WORD_UNAVAILABLE: "word_unavailable", OutputConflictError.PDF_TARGET: "pdf_target",
            REVIEW_CHANGED: "stale", NO_CONTENT: "no_content",
        }
        key = keys.get(error)
        return self._tr("export", key) if key else None

    def _ordered_checked_files(self) -> list[str]:
        """勾选文件按自定义顺序（若有）排列，未列入的按默认顺序追加"""
        return ordered_selection(self._tree_panel.checked_files(), self._custom_order)

    # ===== 任务提交与状态机 =====

    def _submit_task(self, name: str, func: Callable, callback: Callable, args: tuple) -> None:
        """提交带位置参数的任务。仅在未注入管理器时同步执行，避免拒绝后阻塞 UI。"""
        manager = self._services.task_manager if self._services else None
        if manager is None:
            if self._logger is not None:
                self._logger.warning(MODULE_NAME, f"任务管理器不可用，同步执行 {name}")
            self._run_sync(func, callback, args)
            return
        try:
            self._job = Job(manager, self._plugin_id)
            task_id = self._job.submit(name, func, callback, args)
        except Exception as exc:
            self._submission_failed(name, exc)
            return
        # 框架在队列满、超过配额或关闭时返回 None，不会再调用完成回调。
        if task_id is None:
            self._submission_failed(name)

    def _cancel(self) -> None:
        """等待宿主确认工作线程已停止，期间不接受重复提交。"""
        if self._job is not None:
            self._request_cancel(self._job)

    def _request_cancel(self, job: Job) -> None:
        previous = self._state
        self._set_state(_UiState.CANCELLING)
        try:
            job.cancel()
        except Exception as exc:
            self._set_state(previous)
            if self._logger:
                self._logger.error(MODULE_NAME, f"请求取消任务失败：{exc}")
            Message.error(self, self._tr("task", "cancel_failed"))

    def _cancelled(self, status, error) -> bool:
        """正常完成优先于迟到的取消请求，不把已提交的成果误报为取消。"""
        if status != TaskStatus.CANCELLED and not isinstance(error, TaskCancelled):
            return False
        self._restore_project_state()
        if self._review.report is None:
            self._review.invalidate()
        self._settings_panel.reset_progress()
        self._settings_panel.record("task", "cancelled")
        Message.info(self, self._tr("task", "cancelled"))
        return True

    def _submission_failed(self, name: str, error: Exception | None = None) -> None:
        """恢复被拒绝任务的界面状态，记录任务名与异常，并提供重试建议。"""
        if name in OUTPUT_TASKS:
            self._settings_panel.finish_progress(False)
        if name == TASK_NAME_REVIEW:
            self._review.invalidate()
        self._restore_project_state()
        if self._logger is not None:
            reason = str(error) if error is not None else "后台任务系统未受理"
            self._logger.error(MODULE_NAME, f"提交任务 {name} 失败：{reason}")
        message = (self._tr("task", "submit_failed", error=error) if error is not None
                   else self._tr("task", "submit_rejected"))
        self._settings_panel.append_log(message)
        self._settings_panel.set_status("task", "not_started")
        title = (self._tr("export", "fail_title") if name in OUTPUT_TASKS
                 else self._tr("task", "scan_failed_title"))
        self._show_info(title, message)

    def _run_sync(self, func: Callable, callback: Callable, args: tuple) -> None:
        """同步降级路径：包装为与后台任务一致的回调签名"""
        try:
            result = func(*args)
        except Exception as exc:  # 降级路径须兜底，异常转入统一失败处理
            callback(None, TaskStatus.FAILED, None, exc)
            return
        callback(None, TaskStatus.COMPLETED, result, None)

    def _set_state(self, state: _UiState) -> None:
        """切换界面状态并刷新动作可用性"""
        self._state = state
        if state in {_UiState.IDLE, _UiState.READY}:
            self._job = None
        self._update_cancel()
        self._apply_state()

    def _update_cancel(self) -> None:
        busy = self._state not in {_UiState.IDLE, _UiState.READY}
        cancelling = self._state == _UiState.CANCELLING
        self._header.cancel.setText(self._tr("task", "cancelling" if cancelling else "cancel"))
        self._header.cancel.setVisible(busy)
        self._header.cancel.setEnabled(not cancelling)
        self._header.rules.setVisible(not busy)

    def _apply_state(self) -> None:
        """按状态机转换表刷新工具栏动作可用性（导出另需勾选非空）"""
        ready = self._state == _UiState.READY
        selected = self._tree_panel.checked_count() > 0
        self._pages.setCurrentIndex(int(bool(self._project_root)))
        self._header.set_project(self._project_root)
        self._header.plans.setEnabled(ready)
        self._welcome.resume.setEnabled(self._state == _UiState.IDLE)
        self._tree_panel.setEnabled(ready)
        self._review.set_enabled(ready, selected)
        self._settings_panel.tools.setEnabled(ready)
        self._settings_panel.preview.setEnabled(selected)
        for key, action in self._actions.items():
            available = self._state in _ACTION_STATES[key]
            if key in {"start_export", "sort_files"}:
                available = available and selected
            action.setEnabled(available)

    # ===== 国际化与提示 =====

    def _show_info(self, title: str, message: str) -> None:
        """非阻塞结果提示，按钮也遵循当前插件的语言覆盖。"""
        Dialog.info(self, title, message, ok_text=self._tr("dialog", "acknowledge"))

    def _retranslate_ui(self) -> None:
        """语言切换：重取工具栏与各面板文案"""
        for key, action in self._actions.items():
            action.setText(self._tr("toolbar", key))
        self._update_cancel()
        self._welcome.retranslate()
        self._welcome.recent(self._memory.last)
        self._header.set_project(self._project_root)
        self._tree_panel.retranslate()
        self._settings_panel.retranslate()
        self._delivery.result.retranslate()

    def _on_plugin_language_changed(self, plugin_id: str, _language: str) -> None:
        """本插件语言覆盖变化时重取文案（比对插件 UUID）"""
        if plugin_id == self._plugin_id:
            self._retranslate_ui()

    def _tr(self, group: str, key: str, **params) -> str:
        """取词辅助：门面缺失时降级返回键名"""
        if self._i18n is None:
            return key
        return self._i18n.tr(group, key, **params)
