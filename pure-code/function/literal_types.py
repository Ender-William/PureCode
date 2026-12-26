"""通用字面量和由语法确定结束标记的块注释。"""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Literal:
    """end 为保留片段末尾，若 block_end 非空则指向动态块注释起始标记之后。"""

    end: int
    unfinished: bool = False
    block_end: str = ""
    replacement: str | None = None


def bounded(text: str, start: int, marker: str) -> Literal:
    """按字面结束标记保留原始字符串，未闭合时保留余下源码并标记复核。"""
    end = text.find(marker, start)
    if end < 0:
        return Literal(len(text), True)
    return Literal(end + len(marker))
