"""先在目标目录生成完整的文档，成功关闭文件后才替换最终路径。"""

import os
import time
import traceback
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import BinaryIO, Callable
from zipfile import BadZipFile, ZipFile

from docx.document import Document

from utils.i_logger import ILogger

from .operation import checkpoint
from .output_guard import INVALID_PACKAGE, OutputTarget

MODULE_NAME = "pure-code.atomic_output"
TEMP_PREFIX = ".pure-code-"
TEMP_SUFFIX = ".tmp"
DOCX_REQUIRED_PARTS = frozenset({"[Content_Types].xml", "word/document.xml"})
# Windows 上刚关闭的文件可能短暂处于占用状态。总等待限制为 300 毫秒。
RETRY_DELAYS_SECONDS = (0.03, 0.09, 0.18)


def save_atomically(document: Document, target: OutputTarget, logger: ILogger | None) -> None:
    """将排版后的文档写入已检查的目标。冲突抛出 OutputConflictError，写入失败抛出 OSError。"""
    publish(target, lambda stream: _serialize(document, stream), _verify_package, logger)


def publish(target: OutputTarget, write: Callable[[BinaryIO], None],
            verify: Callable[[BinaryIO], None], logger: ILogger | None) -> None:
    """对同目录暂存文件执行写入、同步和回读，提交前任一步失败均保留原目标。"""
    temporary: Path | None = None
    try:
        with NamedTemporaryFile(dir=target.path.parent, prefix=TEMP_PREFIX,
                                suffix=TEMP_SUFFIX, delete=False) as stream:
            temporary = Path(stream.name)
            write(stream)
            stream.flush()
            os.fsync(stream.fileno())
            verify(stream)
        # Windows 替换前必须先释放暂存句柄，避免跨卷复制或先删除旧文件。
        _retry_if_busy(lambda: _replace(temporary, target))
    except BaseException as error:  # 中断时也只清理本次暂存，原异常始终上抛
        if temporary is not None:
            _discard(temporary, error, logger)
        raise


def _serialize(document: Document, stream: BinaryIO) -> None:
    """确保 python-docx 写包失败后，内部 ZIP 在外层暂存句柄关闭前完成释放。"""
    try:
        document.save(stream)
    except BaseException as error:
        # python-docx 1.2 的异常栈可能持有未关闭的 ZIP。此时清理已退出栈帧的局部
        # 引用，防止其析构再访问已关闭的流，保留原始异常与回溯中的调用位置。
        traceback.clear_frames(error.__traceback__)
        raise


def _replace(temporary: Path, target: OutputTarget) -> None:
    """每次重试都复核目标，避免等待期间覆盖其他操作刚保存的结果。"""
    checkpoint()
    target.check_unchanged()
    if target.original is None and os.name == "nt":
        # Windows 的 rename 不覆盖刚出现的同名路径。
        os.rename(temporary, target.path)
        return
    os.replace(temporary, target.path)


def _retry_if_busy(action: Callable[[], None]) -> None:
    """仅对短暂的权限冲突做有限重试，持续占用和其他错误向上传递。"""
    for delay in RETRY_DELAYS_SECONDS:
        try:
            action()
            return
        except PermissionError:
            time.sleep(delay)
    action()


def _verify_package(stream: BinaryIO) -> None:
    """检查 Word 包的关键部件和 CRC，避免不完整的写入被当成成功。"""
    try:
        with ZipFile(stream) as archive:
            if not DOCX_REQUIRED_PARTS.issubset(archive.namelist()) or archive.testzip() is not None:
                raise OSError(INVALID_PACKAGE)
    except BadZipFile as exc:
        raise OSError(INVALID_PACKAGE) from exc


def _discard(path: Path, error: BaseException, logger: ILogger | None) -> None:
    """清理失败时给原异常附加路径并记录日志，保留最初失败的原因。"""
    try:
        _retry_if_busy(lambda: path.unlink(missing_ok=True))
    except OSError as cleanup_error:
        message = f"清理导出暂存文件失败：{path}（{cleanup_error}）"
        error.add_note(message)
        if logger is not None:
            logger.warning(MODULE_NAME, message)
