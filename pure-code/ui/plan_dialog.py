"""重开目录或手动管理方案时核对同一份文件变化列表。"""

from typing import Callable

from PySide6.QtCore import QSignalBlocker, Signal
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from InstructionX_UIKit.components import Button, CheckBox, ComboBox, Dialog, LineEdit, ListWidget

from ..function.project_plan import LAST_SESSION, MAX_NAME, ProjectChanges, ProjectPlan
from ..function.project_scanner import ScanResult
from .controls import Caption, Tool

PLAN_WIDTH = 590
PLAN_HEIGHT = 460


class PlanDialog(Dialog):
    """启动时提供恢复或重新筛选，工作区内还可命名、删除与遗忘。"""

    save_requested = Signal(str)
    remove_requested = Signal(str)
    forget_requested = Signal()

    def __init__(self, tr: Callable, scan: ScanResult, plans: dict[str, ProjectPlan],
                 parent=None, manage: bool = False) -> None:
        title = tr("project", "title" if manage else "resume_title")
        super().__init__(parent, title, tr("project", "restore"), tr("dialog", "cancel"))
        self._tr = tr
        self._scan = scan
        self._plans = plans
        self.fresh = False
        self._names = ComboBox(parent=self)
        self._name = LineEdit(placeholder=tr("project", "name"), parent=self)
        self._summary = Caption(self, 14, "text.primary", 600)
        self._changes = ListWidget(parent=self)
        self._new = CheckBox(tr("project", "include_new"), parent=self)
        self._delete = Button(tr("project", "remove"), variant="text", parent=self)
        self._save = Tool("bookmark", self)
        self.set_content(self._build(manage))
        self.populate(plans)
        self.resize(PLAN_WIDTH, PLAN_HEIGHT)

    def _build(self, manage: bool) -> QWidget:
        body = QWidget(self)
        layout = QVBoxLayout(body)
        if manage:
            layout.addLayout(self._edit_bar())
        else:
            self._delete.hide()
            self._save.hide()
            self._name.hide()
        layout.addLayout(self._selection_bar(manage))
        layout.addWidget(self._summary)
        layout.addWidget(self._changes, 1)
        layout.addWidget(self._new)
        self._names.currentIndexChanged.connect(self._details)
        self._new.toggled.connect(self._enable_restore)
        layout.addLayout(self._footer(manage))
        return body

    def _selection_bar(self, manage: bool) -> QHBoxLayout:
        row = QHBoxLayout()
        row.addWidget(self._names, 1)
        if manage:
            row.addWidget(self._delete)
            self._delete.clicked.connect(self._confirm_remove)
        return row

    def _edit_bar(self) -> QHBoxLayout:
        row = QHBoxLayout()
        self._name.setMaxLength(MAX_NAME)
        self._save.setText(self._tr("project", "save"))
        self._save.setEnabled(False)
        self._name.textChanged.connect(lambda name: self._save.setEnabled(bool(name.strip())))
        self._name.returnPressed.connect(self._save.click)
        self._save.clicked.connect(self._save_plan)
        row.addWidget(self._name, 1)
        row.addWidget(self._save)
        return row

    def _footer(self, manage: bool) -> QHBoxLayout:
        row = QHBoxLayout()
        hint = Caption(self, 12)
        hint.setText(self._tr("project", "auto"))
        hint.setWordWrap(True)
        row.addWidget(hint, 1)
        if manage:
            button = Button(self._tr("project", "forget"), variant="danger", parent=self)
            button.clicked.connect(self._confirm_forget)
        else:
            button = Button(self._tr("project", "other"), parent=self)
            button.clicked.connect(self._fresh)
        row.addWidget(button)
        return row

    def _fresh(self) -> None:
        self.fresh = True
        self.accept()

    def populate(self, plans: dict[str, ProjectPlan], current: str = LAST_SESSION) -> None:
        """保存或移除项目方案后保持下拉列表与当前选项一致。"""
        self._plans = plans
        self._keys = sorted(plans, key=str.casefold)
        labels = [key or self._tr("project", "last") for key in self._keys]
        with QSignalBlocker(self._names):
            self._names.set_items(labels)
            if current in self._keys:
                self._names.setCurrentIndex(self._keys.index(current))
        self._details()

    def _key(self) -> str:
        index = self._names.currentIndex()
        return self._keys[index] if 0 <= index < len(self._keys) else LAST_SESSION

    def _details(self) -> None:
        """变更按相对路径显示，新增文件默认不进入保存结果。"""
        self._changes.clear()
        self._new.setChecked(False)
        self._delete.setEnabled(bool(self._key()))
        if not self._plans:
            self._summary.setText(self._tr("project", "none"))
            self._new.hide()
            self.ok_button().setEnabled(False)
            return
        self._delta = ProjectChanges.compare(self._plans[self._key()], self._scan.stamps)
        self._summary.setText(self._tr(
            "project", "overview", count=len(self._delta.checked), added=len(self._delta.added),
            missing=len(self._delta.missing), changed=len(self._delta.changed)))
        self._populate_changes()
        self._new.setVisible(bool(self._delta.added))
        self._enable_restore()

    def _populate_changes(self) -> None:
        entries = []
        for key, paths in (("add", self._delta.added), ("missing", self._delta.missing),
                           ("changed", self._delta.changed)):
            label = self._tr("project", key)
            entries.extend(f"{label}    {path}" for path in paths)
        self._changes.addItems(entries or [self._tr("project", "unchanged")])

    def restored(self) -> ProjectPlan:
        """返回确认后的方案，仅恢复本次扫描范围内的相对路径。"""
        return self._delta.restore(self._plans[self._key()], set(self._scan.extension_counts),
                                   self._new.isChecked())

    def _enable_restore(self) -> None:
        available = bool(self._plans and self.restored().extensions)
        self.ok_button().setEnabled(available)
        self.ok_button().setToolTip("" if available else self._tr("project", "reset_hint"))

    def _save_plan(self) -> None:
        name = self._name.text().strip()
        if name in self._plans:
            self._confirm("overwrite", self._tr("project", "confirm_update", name=name),
                          lambda: self.save_requested.emit(name))
        elif name:
            self.save_requested.emit(name)

    def _confirm_remove(self) -> None:
        name = self._key()
        self._confirm("remove", self._tr("project", "confirm_remove", name=name),
                      lambda: self.remove_requested.emit(name))

    def _confirm_forget(self) -> None:
        self._confirm("forget", self._tr("project", "forget_msg"), self.forget_requested.emit)

    def _confirm(self, key: str, message: str, action: Callable) -> None:
        title = self._tr("project", key)
        Dialog.confirm(self, title, message, on_result=lambda yes: action() if yes else None,
                       ok_text=title, cancel_text=self._tr("dialog", "cancel"))
