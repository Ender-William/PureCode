"""在独立、隐藏的 Microsoft Word 实例中对本次生成的 DOCX 进行实际分页。"""

from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Callable

import pythoncom
from pywintypes import com_error
from win32com.client import DispatchEx

from core.interfaces import IDataProvider
from utils.i_logger import ILogger

from .operation import checkpoint
from .page_selection import PagePreview

MODULE = "pure-code.word_preview"
PREVIEW_PREFIX = "pure-code-preview-"
PREVIEW_NAME = "preview.docx"
WD_EXPORT_PDF = 17
WD_NO_ALERTS = 0
WD_NO_SAVE = 0
WD_STATISTIC_PAGES = 2
DISABLE_MACROS = 3
WORD_UNAVAILABLE = "无法使用本机 Word 分页，请确认已安装并激活 Microsoft Word。"


def _convert(word, source: Path, destination: Path) -> int:
    """仅打开受控临时目录中本次生成的文档，不访问活动窗口或其他文档。"""
    word.Visible = False
    word.DisplayAlerts = WD_NO_ALERTS
    word.AutomationSecurity = DISABLE_MACROS
    document = word.Documents.Open(str(source), ConfirmConversions=False, ReadOnly=True,
                                   AddToRecentFiles=False, Visible=False)
    try:
        checkpoint()
        document.Repaginate()
        count = document.ComputeStatistics(WD_STATISTIC_PAGES)
        checkpoint()
        document.ExportAsFixedFormat(OutputFileName=str(destination), ExportFormat=WD_EXPORT_PDF,
                                     OpenAfterExport=False, IncludeDocProps=False)
        return count
    finally:
        document.Close(SaveChanges=WD_NO_SAVE)


def _paginate(source: Path, destination: Path) -> int:
    """工作线程成对初始化和释放 COM，即使 Word 拒绝打开或导出也关闭独立实例。"""
    pythoncom.CoInitializeEx(pythoncom.COINIT_APARTMENTTHREADED)
    try:
        word = DispatchEx("Word.Application")
        try:
            return _convert(word, source, destination)
        finally:
            word.Quit(SaveChanges=WD_NO_SAVE)
    finally:
        pythoncom.CoUninitialize()


class WordPreview:
    """借用宿主分配的私有资产目录，预览结果读入内存后立即清理临时文件。"""

    def __init__(self, provider: IDataProvider | None, plugin_id: str | None, logger: ILogger) -> None:
        self._provider = provider
        self._id = plugin_id
        self._logger = logger

    def render(self, generate: Callable[[Path], dict]) -> PagePreview:
        """通过生成函数写入已确认版式，返回完整快照。无 Word 时只影响预览。"""
        base = self._provider.get_plugin_assets_dir(self._id) if self._id and self._provider else None
        with TemporaryDirectory(prefix=PREVIEW_PREFIX, dir=base) as directory:
            source = Path(directory).resolve() / PREVIEW_NAME
            destination = source.with_suffix(".pdf")
            generate(source)
            checkpoint()
            try:
                count = _paginate(source, destination)
            except (com_error, AttributeError, OSError) as exc:
                self._logger.error(MODULE, f"Word 分页失败：{exc}")
                raise RuntimeError(WORD_UNAVAILABLE) from exc
            checkpoint()
            return PagePreview.verified(destination.read_bytes(), count)
