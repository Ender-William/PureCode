"""文件顺序保持与选择合并，无 UI 依赖。"""


def ordered_selection(checked: list[str], preferred: list[str] | None) -> list[str]:
    """在一次遍历中保留仍勾选的自定义顺序，再按原顺序追加新选项。"""
    if not preferred:
        return checked
    selected = set(checked)
    known = set(preferred)
    ordered = [path for path in preferred if path in selected]
    ordered.extend(path for path in checked if path not in known)
    return ordered
