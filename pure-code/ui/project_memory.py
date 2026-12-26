"""处理项目恢复确认、命名方案窗口和延迟合并的私有记录写入。"""

from functools import partial
from typing import Callable

from PySide6.QtCore import QObject, QTimer
from PySide6.QtWidgets import QDialog, QWidget

from InstructionX_UIKit.components import Message

from ..function.project_plan import LAST_SESSION, MAX_NAMED_PLANS, ProjectPlan
from ..function.project_scanner import ScanResult
from ..function.project_store import ProjectStorageError, ProjectStore
from .plan_dialog import PlanDialog

SAVE_DELAY_MS = 650


class ProjectMemory(QObject):
    """把存储操作与主窗口导航分离，自动保存只覆盖上次选择。"""

    def __init__(self, tr: Callable, store: ProjectStore | None, snapshot: Callable,
                 apply: Callable, parent: QWidget) -> None:
        super().__init__(parent)
        self._tr = tr
        self._store = store
        self._snapshot = snapshot
        self._apply = apply
        self._scan = None
        self._paused = set()
        self._timer = QTimer(self, interval=SAVE_DELAY_MS, singleShot=True)
        self._timer.timeout.connect(self._save)
        self.output = ""
        self.document = {}
        self.patterns = ()
        self.last = self._recent()

    def _recent(self) -> str:
        try:
            return self._store.last_path() if self._store else ""
        except ProjectStorageError:
            return ""

    def start(self, scan: ScanResult, plan: ProjectPlan | None) -> None:
        """进入新项目，清除上一个项目的输出和页面设置。"""
        self._timer.stop()
        self._scan = scan
        self.output = plan.output if plan else ""
        self.document = dict(plan.document) if plan else {}
        self.patterns = plan.patterns if plan else ()

    def schedule(self) -> None:
        """同一次勾选、排序或模板编辑产生的通知只保存一次。"""
        if self._store and self._scan and self._scan.root not in self._paused:
            self._timer.start()

    def flush(self) -> None:
        """切换项目、插件卸载或延迟到期时保存。失败暂停自动重试。"""
        if self._timer.isActive():
            self._timer.stop()
            self._save()

    def _save(self) -> None:
        if self._scan is None or self._scan.root in self._paused:
            return
        try:
            self._store.save(self._scan.root, self._snapshot())
            self.last = self._scan.root
        except ProjectStorageError:
            self._paused.add(self._scan.root)
            Message.warning(self.parent(), self._tr("project", "error"))

    def output_saved(self, path: str) -> None:
        """只记录实际导出成功的路径。"""
        self.output = path
        self.schedule()
        self.flush()

    def _read(self, root: str) -> dict[str, ProjectPlan]:
        if not self._store:
            return {}
        try:
            return self._store.load(root)
        except ProjectStorageError:
            self._paused.add(root)
            Message.warning(self.parent(), self._tr("project", "bad"))
            return {}

    def restore(self, scan: ScanResult, fresh: Callable, cancelled: Callable) -> None:
        """打开项目先让用户核对变化，取消时不切换项目。"""
        plans = self._read(scan.root)
        if not plans:
            fresh()
            return
        dialog = PlanDialog(self._tr, scan, plans, self.parent())
        try:
            if dialog.exec() != QDialog.DialogCode.Accepted:
                cancelled()
            elif dialog.fresh:
                fresh()
            else:
                self._apply(scan, dialog.restored())
        finally:
            dialog.deleteLater()

    def manage(self) -> None:
        """管理命名方案，保存或删除后可继续使用当前列表。"""
        if not self._store or not self._scan:
            return
        self.flush()
        scan = self._scan
        dialog = PlanDialog(self._tr, scan, self._read(scan.root), self.parent(), manage=True)
        dialog.save_requested.connect(partial(self._save_named, dialog))
        dialog.remove_requested.connect(partial(self._remove, dialog))
        dialog.forget_requested.connect(partial(self._forget, dialog))
        try:
            if dialog.exec() == QDialog.DialogCode.Accepted:
                self._apply(scan, dialog.restored())
        finally:
            dialog.deleteLater()

    def _save_named(self, dialog: PlanDialog, name: str) -> None:
        root = self._scan.root
        try:
            self._store.save(root, self._snapshot(), name)
            self._paused.discard(root)
            dialog.populate(self._store.load(root), name)
        except ProjectStorageError as exc:
            text = (self._tr("project", "limit", count=MAX_NAMED_PLANS)
                    if str(exc) == ProjectStorageError.NAME else self._tr("project", "error"))
            Message.error(dialog, text)
            return
        message = (self._tr("project", "memory") if self._store.memory_only
                   else self._tr("project", "saved", name=name))
        Message.success(dialog, message)

    def _remove(self, dialog: PlanDialog, name: str) -> None:
        root = self._scan.root
        try:
            self._store.remove(root, name)
            dialog.populate(self._store.load(root))
        except ProjectStorageError:
            Message.error(dialog, self._tr("project", "error"))
            return
        Message.success(dialog, self._tr("project", "delete_done"))

    def _forget(self, dialog: PlanDialog) -> None:
        root = self._scan.root
        try:
            self._store.forget(root)
        except ProjectStorageError:
            Message.error(dialog, self._tr("project", "error"))
            return
        self._timer.stop()
        self._paused.add(root)
        self.last = self._recent()
        dialog.reject()
        Message.info(self.parent(), self._tr("project", "forgotten"))
