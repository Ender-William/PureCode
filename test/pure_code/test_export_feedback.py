"""后台任务异常被框架转为字符串后，仍按实际失败阶段给出建议。"""

from unittest.mock import patch

import pytest

from core.interfaces import TaskStatus

from pure_code.function.output_guard import INVALID_PACKAGE
from pure_code.function.rule_store import RuleStorageError
from pure_code.ui.main_widget import Dialog


@pytest.mark.parametrize("language", ["zh", "en"])
@pytest.mark.parametrize("error,group,key", [
    (RuleStorageError.REGISTRATION, "language", "storage_error"),
    (RuleStorageError.READ, "language", "storage_error"),
    (RuleStorageError.INVALID, "language", "storage_error"),
    (INVALID_PACKAGE, "export", "invalid_package"),
])
def test_specific_guidance_for_background_failure(widget, translator, language, error, group, key):
    """错误弹窗和处理日志跟随插件语言，排查日志仍保留服务原始错误。"""
    widget._i18n.tr = translator(language)
    expected = widget._tr(group, key)
    with patch.object(Dialog, "info") as notice:
        widget._handle_export_result(TaskStatus.FAILED, None, error)
    assert notice.call_args.args[2] == expected
    assert notice.call_args.kwargs["ok_text"] == widget._tr("dialog", "acknowledge")
    assert expected in widget._settings_panel._log_view.toPlainText()
    assert error in widget._logger.error.call_args.args[1]


def test_other_failure_retains_details(widget, translator):
    """其他错误仍显示原始原因，避免用固定提示掩盖问题。"""
    widget._i18n.tr = translator("en")
    reason = "permission denied"
    with patch.object(Dialog, "info") as notice:
        widget._report_export_failure(reason)
    assert notice.call_args.args[2] == widget._tr("export", "fail_msg", error=reason)
    assert reason in widget._settings_panel._log_view.toPlainText()
