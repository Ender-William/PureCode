"""使用模拟的独立 Word 实例检查调用契约、资源释放和取消边界。"""

from io import BytesIO
from pathlib import Path
from unittest.mock import Mock

import pytest
from docx import Document
from pypdf import PdfWriter

from core.task.cancellation import CancellationToken, TaskCancelled
from pure_code.function import word_preview
from pure_code.function.document_options import DocumentOptions
from pure_code.function.export_pipeline import REVIEW_CHANGED
from pure_code.function.manifest import ReviewOptions
from pure_code.function.operation import perform
from pure_code.function.word_preview import WORD_UNAVAILABLE, WordPreview
from pure_code.service import PureCodeService


def _pdf(**kwargs):
    """生成可被独立回读的两页固定版式。"""
    assert not kwargs["OpenAfterExport"] and not kwargs["IncludeDocProps"]
    stream = BytesIO()
    with PdfWriter() as writer:
        writer.add_blank_page(width=100, height=200)
        writer.add_blank_page(width=200, height=200)
        writer.write(stream)
    Path(kwargs["OutputFileName"]).write_bytes(stream.getvalue())


@pytest.fixture
def office(tmp_path, monkeypatch):
    """隔离宿主目录、COM 初始化和 Word 进程。"""
    assets = tmp_path / "assets"
    assets.mkdir()
    provider = Mock()
    provider.get_plugin_assets_dir.return_value = str(assets)
    com = Mock()
    monkeypatch.setattr(word_preview, "pythoncom", com)
    dispatch = Mock()
    word = dispatch.return_value
    doc = word.Documents.Open.return_value
    doc.ComputeStatistics.return_value = 2
    doc.ExportAsFixedFormat.side_effect = _pdf
    monkeypatch.setattr(word_preview, "DispatchEx", dispatch)
    monkeypatch.setattr("pure_code.service.LoggerManager", Mock)
    return provider, dispatch, word, doc, com, assets


def test_private_generated_input_only(office, tmp_path):
    """检查活动文档隔离、临时目录、页数、顺序、只读、关闭及 COM 平衡。"""
    provider, dispatch, word, doc, com, assets = office
    preview = WordPreview(provider, "local-id", Mock())
    result = preview.render(lambda path: path.write_bytes(b"generated"))
    dispatch.assert_called_once_with("Word.Application")
    args, kwargs = word.Documents.Open.call_args
    assert Path(args[0]).is_relative_to(assets) and kwargs["ReadOnly"]
    assert not kwargs["Visible"] and not kwargs["AddToRecentFiles"] and not word.Visible
    assert result.total == 2 and word.AutomationSecurity == word_preview.DISABLE_MACROS
    doc.Repaginate.assert_called_once()
    doc.Close.assert_called_once_with(SaveChanges=0)
    word.Quit.assert_called_once_with(SaveChanges=0)
    com.CoUninitialize.assert_called_once()
    provider.get_plugin_assets_dir.assert_called_once_with("local-id")
    assert not list(assets.iterdir())


@pytest.mark.parametrize("stage", ["start", "open", "render", "close", "cancel"])
def test_word_failure_releases_resources(office, stage):
    """启动、打开、导出、关闭异常及取消均回收所属资源。"""
    provider, dispatch, word, doc, com, assets = office
    preview = WordPreview(provider, "local-id", Mock())
    token = CancellationToken()
    if stage == "cancel":
        doc.Repaginate.side_effect = token.cancel
    else:
        action = {"start": dispatch, "open": word.Documents.Open, "render": doc.ExportAsFixedFormat, "close": doc.Close}
        action[stage].side_effect = OSError("office unavailable")
    with pytest.raises(TaskCancelled if stage == "cancel" else RuntimeError) as error:
        perform(token, lambda p: p.touch(), operation=preview.render)
    assert stage == "cancel" or str(error.value) == WORD_UNAVAILABLE
    assert word.Quit.call_count == int(stage != "start")
    assert doc.Close.call_count == int(stage not in {"start", "open"})
    com.CoUninitialize.assert_called_once()
    assert not list(assets.iterdir())


def test_changed_input_never_starts_word(office, tmp_path):
    """源码变动先触发检查失效，不在 Word 打开不一致的内容。"""
    service = PureCodeService()
    source = tmp_path / "file.py"
    source.write_bytes(b"x = 23")
    options = ReviewOptions()
    revision = service.review_files(tmp_path, [source.name], options).revision
    source.write_bytes(b"x = 45")
    with pytest.raises(ValueError, match=REVIEW_CHANGED):
        service.preview_document(tmp_path, [source.name], options, revision, DocumentOptions())
    office[1].assert_not_called()
    service.run_export(tmp_path, [source.name], tmp_path / "result.docx")
    assert Document(tmp_path / "result.docx").paragraphs[-1].text == "x = 45"
