"""验证保存过程不破坏上次文档、其他进程的新内容或用户源码。"""

import gc
import os
import sys
from pathlib import Path
from unittest.mock import Mock, patch
from zipfile import ZipFile

import pytest
from docx import Document
from docx.document import Document as WordDocument

from core.interfaces import TaskStatus
from utils.i_logger import ILogger

from pure_code.function import atomic_output
from pure_code.function.document_exporter import DocxExporter, FileBlock
from pure_code.function.output_guard import OutputConflictError
from pure_code.service import PureCodeService
from pure_code.ui.main_widget import Dialog, _UiState

BLOCKS = [FileBlock("demo.py", "print('新内容')")]


@pytest.fixture
def previous(tmp_path):
    """写入一份可回读的既有 Word 文档，用于验证字节级保护。"""
    path = tmp_path / "既有文档.docx"
    document = Document()
    document.add_paragraph("old")
    document.save(str(path))
    return path


def _assert_unchanged(path, before):
    """校验旧文档、可读性及暂存清理。"""
    assert path.read_bytes() == before
    assert Document(path).paragraphs[0].text == "old"
    assert not list(path.parent.glob(atomic_output.TEMP_PREFIX + "*"))


@pytest.mark.parametrize("exists", [True, False])
@pytest.mark.parametrize("error", [OSError("disk full"), KeyboardInterrupt()])
def test_partial_write_never_published(previous, exists, error):
    """写入一部分后中断。新目标不留半份文档，旧目标仍可打开。"""
    target = previous if exists else previous.with_name("new.docx")
    before = previous.read_bytes()

    def interrupted(document, stream):
        assert Path(stream.name).parent == target.parent
        stream.write(b"partial")
        assert previous.read_bytes() == before
        raise error

    with patch.object(WordDocument, "save", interrupted):
        with pytest.raises(type(error)) as raised:
            DocxExporter().write(target, "project", BLOCKS)
    assert raised.value is error
    assert target.exists() == exists
    _assert_unchanged(previous, before)


@pytest.mark.parametrize("failure", ["sync", "missing_parts", "bad_zip", "bad_crc"])
def test_sync_and_package_failures_keep_original(previous, failure):
    """刷盘异常、无效 ZIP、缺少部件或校验失败均发生在替换之前。"""
    before = previous.read_bytes()
    failures = {
        "sync": patch.object(os, "fsync", side_effect=OSError("flush failed")),
        "missing_parts": patch.object(ZipFile, "namelist", return_value=[]),
        "bad_zip": patch.object(WordDocument, "save", lambda doc, stream: stream.write(b"bad")),
        "bad_crc": patch.object(ZipFile, "testzip", return_value="word/document.xml"),
    }
    with failures[failure], pytest.raises(OSError):
        DocxExporter().write(previous, "demo", BLOCKS)
    _assert_unchanged(previous, before)


def test_interrupted_zip_cleanup_does_not_access_closed_stream(previous, monkeypatch):
    """模拟 python-docx 内部写包中断，释放内部 ZIP 时不能再次访问已关闭的暂存。"""
    before = previous.read_bytes()
    residual = []
    monkeypatch.setattr(sys, "unraisablehook", lambda event: residual.append(str(event.exc_value)))
    with patch.object(ZipFile, "writestr", side_effect=OSError("interrupted")):
        with pytest.raises(OSError, match="interrupted"):
            DocxExporter().write(previous, "demo", BLOCKS)
    gc.collect()
    assert not residual
    _assert_unchanged(previous, before)


def test_win32_busy_retry_stops_when_locked(previous):
    """持续占用只做有限次重试，保留旧文档和原始异常。"""
    before = previous.read_bytes()
    error = PermissionError("in use")
    with patch.object(os, "replace", side_effect=error) as replace:
        with patch.object(atomic_output.time, "sleep") as sleep:
            with pytest.raises(PermissionError) as raised:
                DocxExporter().write(previous, "demo", BLOCKS)
    assert replace.call_count == len(atomic_output.RETRY_DELAYS_SECONDS) + 1
    assert sleep.call_count == len(atomic_output.RETRY_DELAYS_SECONDS)
    assert raised.value is error
    _assert_unchanged(previous, before)


def test_retry_checks_target_again(previous):
    """另一个调用在重试间隙改写目标时，旧任务不得覆盖新结果。"""
    latest = b"another writer"
    with patch.object(os, "replace", side_effect=PermissionError("busy")) as replace:
        with patch.object(atomic_output.time, "sleep", side_effect=lambda _: previous.write_bytes(latest)):
            with pytest.raises(OutputConflictError) as raised:
                DocxExporter().write(previous, "demo", BLOCKS)
    assert str(raised.value) == OutputConflictError.CHANGED
    replace.assert_called_once()
    assert previous.read_bytes() == latest
    assert not list(previous.parent.glob(atomic_output.TEMP_PREFIX + "*"))


def test_short_lock_can_recover(previous):
    """暂时占用后可重试成功，新文档能完整打开，原来位置无暂存文件。"""
    rename = os.replace
    calls = []

    def busy_once(staged, target):
        calls.append(staged)
        if len(calls) == 1:
            raise PermissionError("busy")
        return rename(staged, target)

    with patch.object(os, "replace", busy_once):
        DocxExporter().write(previous, "demo", BLOCKS)
    assert len(calls) >= 2 and len(set(calls)) == 1
    assert not calls[0].exists()
    assert [p.text for p in Document(previous).paragraphs] == ["demo", "demo.py", BLOCKS[0].code]


@pytest.mark.parametrize("stage", ["collect", "write"])
@pytest.mark.parametrize("exists", [False, True])
def test_external_changes_during_export_win(previous, stage, exists, monkeypatch):
    """处理源文件或生成文档期间出现的新目标和变动过的旧目标都应保留。"""
    monkeypatch.setattr("pure_code.service.LoggerManager", lambda: Mock(spec=ILogger))
    service = PureCodeService()
    source = previous.with_suffix(".py")
    source.write_text("print(42)", encoding="utf-8")
    target = previous if exists else previous.with_name("fresh.docx")

    def changed(current, done, total):
        if done == 0 and bool(current) == (stage == "collect"):
            target.write_bytes(b"new owner")

    with pytest.raises(OutputConflictError) as caught:
        service.run_export(source.parent, [source.name], target, progress=changed)
    assert str(caught.value) == OutputConflictError.CHANGED
    assert target.read_bytes() == b"new owner"
    assert not list(target.parent.glob(atomic_output.TEMP_PREFIX + "*"))
    service._logger.error.assert_called_once()


@pytest.mark.parametrize("contents", [None, "", "# comment only", "\n \t\n"])
def test_empty_output_cannot_replace_saved_document(previous, contents, monkeypatch):
    """源文件缺失、零字节、纯注释或全为空白的结果均不能覆盖旧文档。"""
    monkeypatch.setattr("pure_code.service.LoggerManager", lambda: Mock(spec=ILogger))
    source = previous.with_suffix(".py")
    if contents is not None:
        source.write_text(contents, encoding="utf-8")
    before = previous.read_bytes()
    with pytest.raises(OutputConflictError) as raised:
        PureCodeService().run_export(source.parent, [source.name], previous)
    assert str(raised.value) == OutputConflictError.EMPTY
    _assert_unchanged(previous, before)


def test_cleanup_failure_does_not_mask_write_error(previous):
    """同时发生清理错误时仍能看到原始失败，日志可找到未清理的暂存。"""
    logger = Mock(spec=ILogger)
    failure = OSError("write failed")
    with patch.object(WordDocument, "save", side_effect=failure):
        with patch.object(Path, "unlink", side_effect=OSError("cleanup failed")):
            with pytest.raises(OSError) as raised:
                DocxExporter(logger).write(previous, "project", BLOCKS)
    assert raised.value is failure
    logger.warning.assert_called_once()
    leftover, = previous.parent.glob(atomic_output.TEMP_PREFIX + "*")
    assert str(leftover) in logger.warning.call_args.args[1]
    assert any("cleanup failed" in note for note in failure.__notes__)
    leftover.unlink()


@pytest.mark.parametrize("language", ["zh", "en"])
@pytest.mark.parametrize("error,key", [
    (OutputConflictError.CHANGED, "target_changed"),
    (OutputConflictError.EMPTY, "empty_overwrite"),
])
def test_protected_overwrite_has_specific_guidance(widget, translator, language, error, key):
    """覆盖保护被触发时，UI 应告知原因并允许改选保存位置。"""
    widget._i18n.tr = translator(language)
    widget._project_root = "demo"
    widget._tree_panel.load_files(["main.py"])
    widget._begin_export(["main.py"], "existing.docx")
    with patch.object(Dialog, "info") as notice:
        widget._handle_export_result(TaskStatus.FAILED, None, error)
    assert notice.call_args.args[2] == widget._tr("export", key)
    assert widget._state is _UiState.READY
    assert widget._actions["start_export"].isEnabled()
