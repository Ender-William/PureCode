"""Word 模板字段与输入范围。模板只决定排版，不参与源码清理或规则匹配。"""

from dataclasses import asdict, dataclass, fields

from .source_reader import INVALID_XML

CODE_FONT_NAME = "Consolas"
CODE_FONT_SIZE_PT = 10
PAGE_WIDTH_CM = 21.0
PAGE_HEIGHT_CM = 29.7
PAGE_MARGIN_CM = 2.54
DEFAULT_SPACING = 1.0
FONT_BOUNDS = (6, 30)
SPACING_BOUNDS = (1.0, 3.0)
MARGIN_BOUNDS = (0.8, 6.0)
TEXT_LIMIT = 180
SHORT_LIMIT = 64
BAD_TEMPLATE = "Word 版式参数无效，请检查文本、字号、行距和页边距。"


def _number(value, bounds: tuple) -> float:
    if type(value) not in (int, float) or not bounds[0] <= value <= bounds[1]:
        raise ValueError(BAD_TEMPLATE)
    return float(value)


def _text(value, limit: int) -> str:
    if not isinstance(value, str) or len(value) > limit or INVALID_XML.search(value):
        raise ValueError(BAD_TEMPLATE)
    if any(ch in value for ch in ("\n", "\r", "\t")):
        raise ValueError(BAD_TEMPLATE)
    return value.strip()


@dataclass(frozen=True, slots=True)
class DocumentOptions:
    """API、项目方案与界面共享的 A4 文档模板，缺省还原原版标题和代码样式。"""

    software: str = ""
    version: str = ""
    header: str = ""
    footer: str = ""
    page_numbers: bool = False
    project_title: bool = True
    file_titles: bool = True
    contents: bool = False
    font: str = CODE_FONT_NAME
    font_size: float = CODE_FONT_SIZE_PT
    line_spacing: float = DEFAULT_SPACING
    margin_top: float = PAGE_MARGIN_CM
    margin_bottom: float = PAGE_MARGIN_CM
    margin_left: float = PAGE_MARGIN_CM
    margin_right: float = PAGE_MARGIN_CM
    contents_title: str = "文件目录"

    @classmethod
    def parse(cls, payload: dict | None = None) -> "DocumentOptions":
        """从已保存配置或 API 对象创建模板，未知字段和不合法的值抛出 ValueError。"""
        if payload is None:
            return cls()
        if not isinstance(payload, dict) or set(payload) - {f.name for f in fields(cls)}:
            raise ValueError(BAD_TEMPLATE)
        values = asdict(cls())
        values.update(payload)
        for flag in ("page_numbers", "file_titles", "project_title", "contents"):
            if not isinstance(values[flag], bool):
                raise ValueError(BAD_TEMPLATE)
        _validate_texts(values)
        for side in ("margin_left", "margin_right", "margin_top", "margin_bottom"):
            values[side] = _number(values[side], MARGIN_BOUNDS)
        values["line_spacing"] = _number(values["line_spacing"], SPACING_BOUNDS)
        values["font_size"] = _number(values["font_size"], FONT_BOUNDS)
        return cls(**values)

    def title(self, project: str) -> str:
        """未填写软件名称时使用当前项目目录名，版本号按原文显示。"""
        return " ".join(filter(None, (self.software or project, self.version)))

    def expand(self, value: str, project: str) -> str:
        """只识别白名单占位符。不解释字段路径、表达式或格式说明符。"""
        return (value.replace("{name}", self.software or project)
                .replace("{version}", self.version).replace("{project}", project)).strip()

    def dump(self) -> dict:
        """序列化纯配置，不携带源码内容。"""
        return asdict(self)


def _validate_texts(values: dict) -> None:
    for name in ("software", "version", "header", "footer", "font", "contents_title"):
        limit = SHORT_LIMIT if name in ("version", "font", "contents_title") else TEXT_LIMIT
        values[name] = _text(values[name], limit)
    if not values["font"] or not values["contents_title"]:
        raise ValueError(BAD_TEMPLATE)


def compact_template() -> DocumentOptions:
    """更紧凑的排版起点，用户仍可调整与复核实际分页。"""
    margin = 1.8
    return DocumentOptions(font_size=9, margin_top=margin, margin_bottom=margin,
                           margin_left=margin, margin_right=margin, page_numbers=True,
                           header="{name} {version}", project_title=False)
