"""验证自动化与 UI 的导出目标检查，所有样本均为独立临时文件。"""

import os
import stat
from pathlib import Path
from unittest.mock import Mock, patch

import pytest
from docx import Document

from core.interfaces import TaskStatus
from utils.i_logger import ILogger

from pure_code.function.output_guard import OutputConflictError, OutputTarget
from pure_code.service import PureCodeService
from pure_code.ui.main_widget import Dialog, _UiState


@pytest.fixture
def service(monkeypatch):
    """使用真实业务门面与记录调用的注入日志器。"""
    monkeypatch.setattr("pure_code.service.LoggerManager", lambda: Mock(spec=ILogger))
    return PureCodeService()


@pytest.fixture
def source(tmp_path):
    """构建含空格、中文目录和一份源码的项目。"""
    root = tmp_path / "示例 Project"
    root.mkdir()
    code = root / "demo.py"
    code.write_bytes(b"print(42) # source\r\n")
    return code


@pytest.mark.parametrize("variant", ["direct", "relative", "parent", "case", "hardlink"])
def test_source_alias_is_rejected_before_read(service, source, tmp_path, monkeypatch, variant):
    """核对路径与真实文件身份，拒绝时没有进度、源码读取和写入。"""
    monkeypatch.chdir(tmp_path)
    target = _alias(source, variant)
    before = source.read_bytes()
    progress = Mock()
    with patch.object(service._pipeline, "_read_file") as read:
        with pytest.raises(OutputConflictError) as raised:
            service.run_export(source.parent, [source.name], target, progress=progress)
        read.assert_not_called()
    assert str(raised.value) == OutputConflictError.SOURCE
    progress.assert_not_called()
    service._logger.error.assert_called_once()
    assert before == source.read_bytes()
    if variant == "hardlink":
        assert source.samefile(target) and target.read_bytes() == before


def _alias(source: Path, variant: str) -> Path:
    """生成 Windows 上常见的等价路径及独立目录中的硬链接。"""
    if variant == "hardlink":
        link = source.parent.parent / "alias.docx"
        link.hardlink_to(source)
        return link
    return {
        "direct": source,
        "relative": source.relative_to(Path.cwd()),
        "parent": source.parent / "child" / ".." / source.name,
        "case": source.with_name(source.name.upper() if os.name == "nt" else source.name),
    }[variant]


def test_api_rejects_source_and_unselected_existing_code(service, source):
    """即使调用方过滤了扩展名，也不得把另一份已有代码替换成文档。"""
    other = source.with_suffix(".js")
    other.write_bytes(b"let answer = 42;")
    for target, reason in [(source, OutputConflictError.SOURCE), (other, OutputConflictError.TARGET)]:
        before = target.read_bytes()
        with pytest.raises(OutputConflictError) as raised:
            service.export_code_document(str(source.parent), str(target), extensions=[".py"])
        assert str(raised.value) == reason
        assert target.read_bytes() == before


def test_existing_docx_inside_project_requires_exclusion(service, source):
    """全类型时上次输出也是输入，明确只选源码后可以正常更新。"""
    path = source.with_name("out.DOCX")
    old = Document()
    old.add_paragraph("previous")
    old.save(str(path))
    before = path.read_bytes()
    with pytest.raises(OutputConflictError) as raised:
        service.export_code_document(str(source.parent), str(path))
    assert str(raised.value) == OutputConflictError.SOURCE
    assert path.read_bytes() == before
    result = service.export_code_document(str(source.parent), str(path), extensions=[".py"])
    assert result == {"output_path": str(path), "file_count": 1, "skipped": [], "unmatched": []}
    assert "print(42)" in [p.text for p in Document(path).paragraphs]


def test_same_basename_different_directory_is_allowed(service, source, tmp_path, monkeypatch):
    """同名的不同文件不能误判，API 返回值保留传入的相对路径。"""
    monkeypatch.chdir(tmp_path)
    existing = source.with_name("report.docx")
    existing.write_text("input", encoding="utf-8")
    result = service.run_export(source.parent, [existing.name], "report.docx")
    assert result["output_path"] == "report.docx"
    assert existing.read_text(encoding="utf-8") == "input"
    assert "input" in [p.text for p in Document("report.docx").paragraphs]


def test_symlink_metadata_and_directory_are_rejected(tmp_path):
    """以符号链接元数据覆盖无创建链接权限的 Windows 环境，并验证真实目录。"""
    path = tmp_path / "link.docx"
    identity = os.stat_result((stat.S_IFLNK, 0, 0, 0, 0, 0, 0, 0, 0, 0))
    with patch.object(Path, "lstat", return_value=identity):
        with pytest.raises(OutputConflictError):
            OutputTarget.inspect(path).check_type()
    path.mkdir()
    with pytest.raises(OutputConflictError):
        OutputTarget.inspect(path).check_type()


def test_unknown_target_state_stops_export(service, source, tmp_path):
    """元数据访问被拒绝时不能按新文件继续生成。"""
    target = tmp_path / "protected.docx"
    with patch.object(Path, "lstat", side_effect=PermissionError("denied")):
        with pytest.raises(PermissionError):
            service.run_export(source.parent, [source.name], target)
    assert not target.exists()


@pytest.mark.parametrize("language", ["zh", "en"])
@pytest.mark.parametrize("reason,key", [
    (OutputConflictError.SOURCE, "input_conflict"),
    (OutputConflictError.TARGET, "unsafe_target"),
])
def test_localized_conflict_recovers_export(widget, translator, language, reason, key):
    """框架失败回调中只有异常文本，两种语言均提示正确的解决办法。"""
    widget._i18n.tr = translator(language)
    widget._project_root = "demo"
    widget._tree_panel.load_files(["main.py", "data.py"])
    widget._custom_order = ["data.py", "main.py"]
    widget._begin_export(widget._ordered_checked_files(), "main.py")
    with patch.object(Dialog, "info") as notice:
        widget._handle_export_result(TaskStatus.FAILED, None, reason)
    assert notice.call_args.args[2] == widget._tr("export", key)
    assert widget._tr("export", key) in widget._settings_panel._log_view.toPlainText()
    assert widget._settings_panel._progress_bar.status() == "error"
    assert widget._state == _UiState.READY and widget._actions["start_export"].isEnabled()
    assert widget._ordered_checked_files() == ["data.py", "main.py"]
