"""文件顺序保持与选择合并，无 UI 依赖。"""


from enum import StrEnum


class Movement(StrEnum):
    """批量移动命令，对话框和排序策略共用。"""

    TOP = "top"
    UP = "move_up"
    DOWN = "move_down"
    BOTTOM = "bottom"


def ordered_selection(checked: list[str], preferred: list[str] | None) -> list[str]:
    """在一次遍历中保留仍勾选的自定义顺序，再按原顺序追加新选项。"""
    if not preferred:
        return checked
    selected = set(checked)
    known = set(preferred)
    ordered = [path for path in preferred if path in selected]
    ordered.extend(path for path in checked if path not in known)
    return ordered


def move_paths(paths: list[str], selected: set[str], movement: Movement) -> list[str]:
    """按方向移动每个选区，选中和未选中部分各自保持相对顺序。"""
    if movement in (Movement.TOP, Movement.BOTTOM):
        picked = [path for path in paths if path in selected]
        rest = [path for path in paths if path not in selected]
        return picked + rest if movement == Movement.TOP else rest + picked
    output = list(paths)
    step = -1 if movement == Movement.UP else 1
    indices = range(1, len(output)) if step < 0 else reversed(range(len(output) - 1))
    for idx in indices:
        target = idx + step
        if output[idx] in selected and output[target] not in selected:
            output[target], output[idx] = output[idx], output[target]
    return output
