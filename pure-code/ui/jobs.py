"""一次性后台任务的版本能力检测、取消以及进度节流。"""

from functools import partial
from inspect import getattr_static
from typing import Callable

from core.task.cancellation import CancellationToken

from ..function.operation import perform

REVIEW_PERCENT = 55
PRE_COMMIT_PERCENT = 99
MAX_UPDATES = 100


class Job:
    """优先使用宿主可取消任务，在仅提供普通队列的适配器中注入本次令牌。"""

    def __init__(self, manager, plugin_id: str | None) -> None:
        self._manager = manager
        self._plugin_id = plugin_id
        self._id = None
        self._token = None

    def submit(self, name: str, func: Callable, callback: Callable, args: tuple) -> str | None:
        """注册当前作业；系统繁忙时返回 None，提交异常由调用方报告。"""
        operation = partial(perform, operation=func)
        manager = self._manager
        if getattr_static(manager, "register_cancellable_task", None) is not None:
            submit = manager.register_cancellable_task
        else:
            submit = manager.register_async_task
            self._token = CancellationToken()
            operation = partial(operation, self._token)
        self._id = submit(self._plugin_id, name, operation, callback=callback, args=args)
        return self._id

    def cancel(self) -> None:
        """请求协作取消，保留回调，避免运行中的文档写入被误报为已停止。"""
        if self._token is not None:
            self._token.cancel()
        elif self._id is not None:
            self._manager.request_task_cancellation(self._id)


class ProgressBatch:
    """工作线程每个阶段最多投递约一百次进度，始终保留边界。"""

    def __init__(self, deliver: Callable) -> None:
        self._deliver = deliver
        self._last = None

    def __call__(self, current: str, done: int, total: int) -> None:
        """按进度区间合并密集回调，不改业务层原有的两阶段协议。"""
        marker = bool(current), done * MAX_UPDATES // max(total, 1)
        if marker == self._last and done < total - 1:
            return
        self._last = marker
        self._deliver(current, done, total)


def percentage(current: str, done: int, total: int, writing: bool, review_only: bool) -> int:
    """将处理结束、写入开始的两类空文件名回调映射到连续区间，提交完成前不满格。"""
    split = PRE_COMMIT_PERCENT if review_only else REVIEW_PERCENT
    if current:
        return split * done // max(total, 1)
    if not writing:
        return split
    return split + (PRE_COMMIT_PERCENT - split) * done // max(total, 1)
