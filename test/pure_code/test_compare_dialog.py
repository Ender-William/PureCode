"""UIKit 对照窗口和大文件分段阅读。"""

from pathlib import Path
from unittest.mock import patch

import pytest
from PySide6.QtWidgets import QDialog

from pure_code.function.comparison import PAGE_CHARS, Comparison
from pure_code.function.export_pipeline import ExportPipeline
from pure_code.function.manifest import Action, Choice, ReviewOptions
from pure_code.function.rule_store import RuleStore
from pure_code.ui.compare_dialog import CompareDialog

PLUGIN_DIR = Path(__file__).resolve().parents[2] / "pure-code"


@pytest.fixture
def report(tmp_path):
    """包含普通文件、未匹配文件和超长行。"""
    (tmp_path / "demo.py").write_bytes(b'x = 1 # code\n\nprint(x)\n')
    (tmp_path / "a.txt").write_bytes(b"raw\n")
    (tmp_path / "big.txt").write_bytes(b"A" * PAGE_CHARS + b"tail")
    paths = ["demo.py", "a.txt", "big.txt"]
    pipeline = ExportPipeline(RuleStore(PLUGIN_DIR))
    return pipeline.inspect(tmp_path, paths, ReviewOptions())


def test_diff_preserves_confirmed_result_and_applies_switch(widget, report):
    """初始结果与输出一致，开关实时计算且不改动原文。"""
    item = report.entries[0]
    view = CompareDialog(widget._tr, Comparison(item, False), widget)
    assert view.diff.old_text() == item.source.text
    assert view.diff.new_text() == item.code == "x = 1\n\nprint(x)"
    assert not view.diff.revert_enabled() and view.diff.hunk_count()
    assert not view.ok_button().isEnabled()
    view._blank.click()
    assert view.diff.new_text() == "x = 1\nprint(x)"
    view._keep.click()
    assert view.diff.new_text() == item.source.text
    assert view.options() == (Choice(Action.ORIGINAL), True)
    assert view.ok_button().isEnabled()


def test_long_file_is_readable_to_end(widget, report):
    """超过差异预算后原文和结果能独立读到最后一页。"""
    item = report.entries[-1]
    view = CompareDialog(widget._tr, Comparison(item, False), widget)
    assert view.ok_button().isHidden()
    assert len(view.original.editor.text()) == PAGE_CHARS
    view.cleaned.pager.set_current(2)
    assert view.cleaned.editor.text() == "tail"
    assert len(view.original.editor.text()) == PAGE_CHARS
    view.original.pager.set_current(2)
    assert view.original.editor.text() == "tail"


@pytest.mark.parametrize("accepted", [False, True])
def test_preview_decision_is_transactional(widget, report, accepted):
    """取消不泄漏临时选择，应用只触发一次重新检查。"""
    review = widget._review
    review.show(report, False)
    signals = []
    review.requested.connect(lambda: signals.append(True))
    decision = QDialog.DialogCode.Accepted if accepted else QDialog.DialogCode.Rejected
    with patch.object(CompareDialog, "exec", return_value=decision):
        with patch.object(CompareDialog, "options", return_value=(Choice(Action.ORIGINAL), False)):
            review.compare(report.entries[0])
    assert widget._settings_panel.is_remove_blank_lines() is not accepted
    assert bool(review.choices) == accepted
    assert len(signals) == int(accepted)
