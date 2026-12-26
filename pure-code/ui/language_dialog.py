"""
PureCode 语言设置对话框

左右两列布局：左列顶部为「添加语言」按钮、下方为语言列表；
右列为所选语言的注释规则与文件扩展名表单（保存/删除/恢复内置默认）。
仅视图与事件分发；规则校验、合并与持久化经 RuleStore 完成。
"""

from enum import Enum, auto
from typing import Callable

from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QListWidgetItem,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from InstructionX_UIKit.components import (
    Button,
    Dialog,
    FormLayout,
    LineEdit,
    ListWidget,
    Message,
    Switch,
)

from ..function.models import (
    DEFAULT_ESCAPE_CHAR,
    ERROR_COMMENTS_REQUIRED,
    ERROR_EXTENSIONS_REQUIRED,
    ERROR_NAME_REQUIRED,
    FIELD_BLOCK_COMMENTS,
    FIELD_BUILTIN,
    FIELD_DOCSTRINGS,
    FIELD_ESCAPE_CHAR,
    FIELD_EXTENSIONS,
    FIELD_LINE_COMMENTS,
    FIELD_NAME,
    FIELD_NESTED_BLOCK,
    FIELD_STRING_DELIMITERS,
    validate_rule,
)
from ..function.rule_edit import RuleConflict
from ..function.rule_store import RuleStorageError, RuleStore
from ..function.rule_text_codec import (
    format_block_pairs,
    format_tokens,
    parse_block_pairs,
    parse_tokens,
)

from .controls import Caption, Tool
from .rule_trial import RuleTrial

# ===== 布局常量 =====
DIALOG_MIN_WIDTH = 830
DIALOG_MIN_HEIGHT = 480
LEFT_PANEL_WIDTH = 220

# ===== 表单占位示例（语法样例，非国际化文案）=====
PLACEHOLDER_EXTENSIONS = ".py .pyw"
PLACEHOLDER_LINE = "#"
PLACEHOLDER_BLOCK = "/* */"
PLACEHOLDER_DELIMITERS = "\"\"\" ''' \" '"
PLACEHOLDER_DOCSTRINGS = "\"\"\" '''"


class _EditorMode(Enum):
    """右列表单编辑模式"""

    IDLE = auto()           # 无选中：表单禁用
    EDIT_SELECTED = auto()  # 编辑列表中选中的语言
    ADD_NEW = auto()        # 新增语言（表单清空可编辑）


class LanguageDialog(Dialog):
    """语言设置对话框：管理内置与用户自定义语言的注释规则"""

    def __init__(
        self,
        tr: Callable[..., str],
        rule_store: RuleStore,
        parent=None,
    ) -> None:
        """按插件语言展示规则存储。读取失败抛出 RuleStorageError，由主界面提示。"""
        super().__init__(parent, title=tr("language", "title"),
                         ok_text=tr("dialog", "ok"), cancel_text=tr("dialog", "cancel"))
        self._tr = tr
        self._store = rule_store
        self._mode = _EditorMode.IDLE
        self._clean = ()
        self._escape = DEFAULT_ESCAPE_CHAR
        self.setMinimumSize(DIALOG_MIN_WIDTH, DIALOG_MIN_HEIGHT)
        self.set_content(self._build_content())
        self._reload_list()
        self._apply_mode()
        self._track_form()

    # ===== 视图组装 =====

    def _build_content(self) -> QWidget:
        """组装左右两列"""
        splitter = QSplitter(Qt.Orientation.Horizontal, self)
        splitter.addWidget(self._build_left_panel(splitter))
        splitter.addWidget(self._build_right_panel(splitter))
        splitter.setSizes([LEFT_PANEL_WIDTH, DIALOG_MIN_WIDTH - LEFT_PANEL_WIDTH])
        splitter.setCollapsible(0, False)
        splitter.setCollapsible(1, False)
        return splitter

    def _build_left_panel(self, parent: QWidget) -> QWidget:
        """左列：添加按钮 + 语言列表"""
        panel = QWidget(parent)
        layout = QVBoxLayout(panel)
        add_button = Tool("plus", panel, "primary")
        add_button.setText(self._tr("language", "add"))
        add_button.clicked.connect(self._on_add)
        self._list = ListWidget(parent=panel)
        self._list.currentItemChanged.connect(self._on_selection_changed)
        layout.addWidget(add_button)
        layout.addWidget(self._list, 1)
        self._trial_button = Tool("terminal", panel)
        self._trial_button.setText(self._tr("language", "trial"))
        self._trial_button.clicked.connect(self._trial)
        layout.addWidget(self._trial_button)
        return panel

    def _build_right_panel(self, parent: QWidget) -> QWidget:
        """右列：规则表单 + 操作按钮"""
        panel = QWidget(parent)
        layout = QVBoxLayout(panel)
        hint = QLabel(self._tr("language", "hint"), panel)
        hint.setWordWrap(True)
        layout.addWidget(hint)
        layout.addLayout(self._build_form(panel))
        self._owner = Caption(panel, 12)
        self._owner.setWordWrap(True)
        layout.addWidget(self._owner)
        layout.addLayout(self._build_form_buttons(panel))
        layout.addStretch(1)
        return panel

    def _build_form(self, parent: QWidget) -> FormLayout:
        """规则表单：名称/扩展名/注释符/字符串界定符/文档字符串/嵌套块注释"""
        # 右侧面板已经安装了纵向布局，子表单由 addLayout 接管。
        form = FormLayout()
        self._name_edit = LineEdit(parent=parent)
        self._extensions_edit = LineEdit(placeholder=PLACEHOLDER_EXTENSIONS, parent=parent)
        self._line_edit = LineEdit(placeholder=PLACEHOLDER_LINE, parent=parent)
        self._block_edit = LineEdit(placeholder=PLACEHOLDER_BLOCK, parent=parent)
        self._delimiters_edit = LineEdit(placeholder=PLACEHOLDER_DELIMITERS, parent=parent)
        self._docstrings_edit = LineEdit(placeholder=PLACEHOLDER_DOCSTRINGS, parent=parent)
        self._nested_switch = Switch(parent=parent)
        for key, widget in self._form_rows():
            form.add_row(self._tr("language", key), widget)
        return form

    def _form_rows(self) -> list[tuple[str, QWidget]]:
        """表单字段键与控件的对应表（查表替代重复代码）"""
        return [
            ("name", self._name_edit),
            ("extensions", self._extensions_edit),
            ("line_comments", self._line_edit),
            ("block_comments", self._block_edit),
            ("string_delimiters", self._delimiters_edit),
            ("docstrings", self._docstrings_edit),
            ("nested_block", self._nested_switch),
        ]

    def _build_form_buttons(self, parent: QWidget) -> QHBoxLayout:
        """保存/恢复默认/删除按钮行"""
        row = QHBoxLayout()
        self._save_button = Button(self._tr("language", "save"), variant="primary", parent=parent)
        self._copy_button = Button(self._tr("language", "copy"), parent=parent)
        self._restore_button = Button(self._tr("language", "restore_default"), parent=parent)
        self._delete_button = Button(self._tr("language", "delete"), variant="danger", parent=parent)
        self._copy_button.clicked.connect(self._copy_rule)
        self._save_button.clicked.connect(self._on_save)
        self._restore_button.clicked.connect(self._on_restore)
        self._delete_button.clicked.connect(self._on_delete)
        row.addWidget(self._save_button)
        row.addWidget(self._copy_button)
        row.addWidget(self._restore_button)
        row.addWidget(self._delete_button)
        row.addStretch(1)
        return row

    # ===== 列表与表单联动 =====

    def _reload_list(self, select_name: "str | None" = None) -> None:
        """列表、标记和表单使用同一份规则，读取失败保留现有内容。"""
        self._snapshot = self._store.snapshot()
        with QSignalBlocker(self._list):
            self._list.clear()
            for rule in self._snapshot.by_name.values():
                item = QListWidgetItem(self._display_name(rule))
                item.setData(Qt.ItemDataRole.UserRole, rule[FIELD_NAME])
                self._list.addItem(item)
                if rule[FIELD_NAME] == select_name:
                    self._list.setCurrentItem(item)
        if select_name and self._selected_name():
            self._edit_current()

    def _display_name(self, rule: dict) -> str:
        """列表显示名：自定义语言直呼其名，内置语言附标记"""
        if not rule.get(FIELD_BUILTIN):
            return rule[FIELD_NAME]
        if rule[FIELD_NAME] in self._snapshot.overridden:
            return rule[FIELD_NAME] + self._tr("language", "tag_overridden")
        return rule[FIELD_NAME] + self._tr("language", "tag_builtin")

    def _on_selection_changed(self, current, previous) -> None:
        """未保存时先回退选择，用户确认后再切换表单。"""
        if current is not None:
            self._try_select(current, previous)

    def _try_select(self, item, previous) -> None:
        if not self._dirty():
            self._edit_current()
            return
        with QSignalBlocker(self._list):
            self._list.setCurrentItem(previous)
        self._discard_or(lambda: self._switch_to(item))

    def _switch_to(self, item) -> None:
        with QSignalBlocker(self._list):
            self._list.setCurrentItem(item)
        self._edit_current()

    def _edit_current(self) -> None:
        self._mode = _EditorMode.EDIT_SELECTED
        self._load_form(self._snapshot.by_name[self._selected_name()])
        self._apply_mode()

    def _load_form(self, rule: dict) -> None:
        """将规则填充到表单（内置语言名称只读）"""
        self._escape = rule.get(FIELD_ESCAPE_CHAR, DEFAULT_ESCAPE_CHAR)
        self._name_edit.setText(rule[FIELD_NAME])
        self._name_edit.setReadOnly(bool(rule.get(FIELD_BUILTIN)))
        self._extensions_edit.setText(format_tokens(rule[FIELD_EXTENSIONS]))
        self._line_edit.setText(format_tokens(rule[FIELD_LINE_COMMENTS]))
        self._block_edit.setText(format_block_pairs(rule[FIELD_BLOCK_COMMENTS]))
        self._delimiters_edit.setText(format_tokens(rule[FIELD_STRING_DELIMITERS]))
        self._docstrings_edit.setText(format_tokens(rule.get(FIELD_DOCSTRINGS) or []))
        self._nested_switch.setChecked(bool(rule[FIELD_NESTED_BLOCK]))

    def _apply_mode(self) -> None:
        """按编辑模式刷新表单与按钮可用性"""
        editing = self._mode != _EditorMode.IDLE
        for _key, widget in self._form_rows():
            widget.setEnabled(editing)
        name = self._selected_name()
        builtin = self._store.is_builtin(name) if name else False
        overridden = builtin and name in self._snapshot.overridden
        self._save_button.setEnabled(editing)
        self._trial_button.setEnabled(editing)
        self._copy_button.setEnabled(self._mode == _EditorMode.EDIT_SELECTED)
        self._delete_button.setEnabled(
            self._mode == _EditorMode.EDIT_SELECTED and not builtin)
        self._restore_button.setEnabled(
            self._mode == _EditorMode.EDIT_SELECTED and overridden)
        self._clean = self._form_values()
        self._changed()

    def _selected_name(self) -> "str | None":
        """当前列表选中的语言名"""
        item = self._list.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    # ===== 操作槽函数（仅分发，业务经 RuleStore） =====

    def _on_add(self) -> None:
        """添加语言（槽函数）：清空表单进入新增模式"""
        self._discard_or(self._new_rule)

    def _new_rule(self) -> None:
        self._mode = _EditorMode.ADD_NEW
        self._list.setCurrentRow(-1)
        self._clear_form()
        self._apply_mode()
        self._name_edit.setFocus()

    def _copy_rule(self) -> None:
        """保留规则记号，把名称和扩展名留给使用者重新填写。"""
        self._mode = _EditorMode.ADD_NEW
        self._list.setCurrentRow(-1)
        self._name_edit.setReadOnly(False)
        self._name_edit.clear()
        self._extensions_edit.clear()
        self._apply_mode()
        self._clean = ()
        self._changed()
        self._name_edit.setFocus()
        Message.info(self, self._tr("language", "copy_hint"))

    def _trial(self) -> None:
        """先验证草稿，只把当前表单值传给临时试跑窗口，不修改规则存储。"""
        rule, error = self._collect_form()
        errors = validate_rule(rule) if rule else []
        if error or errors:
            Message.warning(self, error or self._validation_message(errors))
            return
        dialog = RuleTrial(self._tr, self._snapshot.for_processing(rule), self)
        try:
            dialog.exec()
        finally:
            dialog.deleteLater()

    def _on_save(self) -> None:
        """保存当前编辑。"""
        self._save_form()

    def _save_form(self) -> bool:
        rule, error = self._collect_form()
        if error is not None:
            Message.warning(self, error)
            return False
        return self._save_rule(rule)

    def _on_delete(self) -> None:
        """删除（槽函数）：确认后删除自定义语言"""
        name = self._selected_name()
        if name:
            self._confirm_delete(name)

    def _confirm_delete(self, name: str) -> None:
        """按插件语言确认删除，回调固定为打开弹窗时选中的语言。"""
        Dialog.confirm(
            self, self._tr("language", "confirm_delete_title"),
            self._tr("language", "confirm_delete", name=name),
            on_result=lambda ok: self._delete_rule(name, ok),
            ok_text=self._tr("language", "delete"),
            cancel_text=self._tr("dialog", "cancel"))

    def _on_restore(self) -> None:
        """恢复内置默认（槽函数）"""
        name = self._selected_name()
        if name:
            self._discard_or(lambda: self._restore_rule(name))

    # ===== 表单收集与规则操作 =====

    def _collect_form(self) -> "tuple[dict | None, str | None]":
        """收集表单为规则 dict；块注释无法成对时返回错误文案"""
        pairs = parse_block_pairs(self._block_edit.text())
        if pairs is None:
            return None, self._tr("language", "pair_error")
        return {
            FIELD_NAME: self._name_edit.text(),
            FIELD_EXTENSIONS: parse_tokens(self._extensions_edit.text()),
            FIELD_LINE_COMMENTS: parse_tokens(self._line_edit.text()),
            FIELD_BLOCK_COMMENTS: pairs,
            FIELD_STRING_DELIMITERS: parse_tokens(self._delimiters_edit.text()),
            FIELD_DOCSTRINGS: parse_tokens(self._docstrings_edit.text()),
            FIELD_ESCAPE_CHAR: self._escape,
            FIELD_NESTED_BLOCK: self._nested_switch.isChecked(),
        }, None

    def _save_rule(self, rule: dict) -> bool:
        """编辑保存后选中规范化名称，遇到名称或扩展名冲突则保持原表单。"""
        try:
            errors = self._store.save_edit(rule, self._selected_name())
            if errors:
                Message.warning(self, self._validation_message(errors))
                return False
            self._reload_list(select_name=rule[FIELD_NAME].strip())
        except RuleConflict as conflict:
            self._show_conflict(conflict)
            return False
        except RuleStorageError:
            Message.error(self, self._tr("language", "storage_error"))
            return False
        if self._store.memory_only:
            Message.warning(self, self._tr("language", "memory_only"))
        else:
            Message.success(self, self._tr("language", "saved"))
        return True

    def _show_conflict(self, conflict: RuleConflict) -> None:
        if conflict.extension:
            text = self._tr("language", "duplicate_ext", name=conflict.owner, ext=conflict.extension)
        else:
            text = self._tr("language", "duplicate_name", name=conflict.owner)
        Message.warning(self, text)

    def _validation_message(self, errors: list[str]) -> str:
        """翻译表单可产生的校验结果，保留业务层原有中文错误列表契约。"""
        messages = {
            ERROR_NAME_REQUIRED: self._tr("language", "name_required"),
            ERROR_EXTENSIONS_REQUIRED: self._tr("language", "extensions_required"),
            ERROR_COMMENTS_REQUIRED: self._tr("language", "comments_required"),
        }
        fallback = self._tr("language", "save_failed")
        return "\n".join(messages.get(error, fallback) for error in errors)

    def _delete_rule(self, name: str, confirmed: bool) -> None:
        """确认后删除自定义语言并回到空闲态"""
        if not confirmed:
            return
        try:
            self._store.delete_language(name)
            self._reload_list()
        except RuleStorageError:
            Message.error(self, self._tr("language", "storage_error"))
            return
        self._mode = _EditorMode.IDLE
        self._clear_form()
        self._apply_mode()

    def _restore_rule(self, name: str) -> None:
        """恢复内置默认并重载表单"""
        try:
            restored = self._store.restore_builtin(name)
            self._reload_list(select_name=name)
        except RuleStorageError:
            Message.error(self, self._tr("language", "storage_error"))
            return
        self._apply_mode()
        if restored:
            Message.success(self, self._tr("language", "restored"))

    def _clear_form(self) -> None:
        """清空表单（新增模式），名称恢复可编辑"""
        self._escape = DEFAULT_ESCAPE_CHAR
        self._name_edit.setText("")
        self._name_edit.setReadOnly(False)
        self._extensions_edit.setText("")
        self._line_edit.setText("")
        self._block_edit.setText("")
        self._delimiters_edit.setText("")
        self._docstrings_edit.setText("")
        self._nested_switch.setChecked(False)

    def _track_form(self) -> None:
        for _, control in self._form_rows():
            signal = control.toggled if control is self._nested_switch else control.textChanged
            signal.connect(self._changed)

    def _form_values(self) -> tuple:
        return tuple(control.isChecked() if control is self._nested_switch else control.text()
                     for _, control in self._form_rows())

    def _dirty(self) -> bool:
        return self._mode != _EditorMode.IDLE and self._clean != self._form_values()

    def _changed(self) -> None:
        """提示当前扩展名的实际处理者和保存行为，全程使用编辑快照。"""
        name = self._selected_name()
        renamed = name and self._name_edit.text().strip() != name
        self._save_button.setText(self._tr("language", "rename" if renamed else "save"))
        self.ok_button().setText(self._tr("language", "save_close") if self._dirty() else self._tr("dialog", "ok"))
        self._owner.setText(self._owners())

    def _owners(self) -> str:
        owners = {}
        for ext in parse_tokens(self._extensions_edit.text()):
            rule = self._snapshot.rule_for_extension(ext)
            if rule:
                owners.setdefault(rule[FIELD_NAME], []).append(ext)
        return "   ·   ".join(self._tr("language", "effective", ext=", ".join(exts), name=name)
                             for name, exts in owners.items())

    def _discard_or(self, action: Callable) -> None:
        """使用非阻塞确认避免失去编辑内容。"""
        if not self._dirty():
            action()
            return
        Dialog.confirm(
            self, self._tr("language", "discard_title"), self._tr("language", "discard_prompt"),
            ok_text=self._tr("language", "discard"), cancel_text=self._tr("language", "back"),
            on_result=lambda ok: action() if ok else None)

    def showEvent(self, event) -> None:
        """窗口第一次显示时直接给出一条可编辑规则。"""
        super().showEvent(event)
        if self._mode == _EditorMode.IDLE and self._list.count():
            self._list.setCurrentRow(0)

    def accept(self) -> None:
        """确定时保存尚未提交的表单，校验或持久化失败则不关闭。"""
        if not self._dirty() or self._save_form():
            super().accept()

    def reject(self) -> None:
        """取消、Esc 和标题栏关闭均保护未保存的编辑。"""
        self._discard_or(super().reject)
