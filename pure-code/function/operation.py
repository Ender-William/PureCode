"""为同一工作线程中的处理步骤传递宿主的协作取消令牌。"""

from contextvars import ContextVar
from typing import Callable

from core.task.cancellation import CancellationToken

_CURRENT: ContextVar[CancellationToken | None] = ContextVar("pure_code_operation", default=None)


def perform(token: CancellationToken, *args, operation: Callable):
    """执行一个业务操作，完成或失败后恢复线程上下文，不污染复用的线程。"""
    context = _CURRENT.set(token)
    try:
        checkpoint()
        return operation(*args)
    finally:
        _CURRENT.reset(context)


def checkpoint() -> None:
    """在可中断边界确认停止，抛出宿主 TaskCancelled；同步 API 默认无令牌。"""
    token = _CURRENT.get()
    if token is not None:
        token.raise_if_cancelled()
