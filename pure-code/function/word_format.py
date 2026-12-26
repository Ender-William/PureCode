"""Word A4 页面、页眉页脚、目录和正文样式。只生成内部书签和标准页码域。"""

from docx.enum.text import WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt

from .document_options import PAGE_HEIGHT_CM, PAGE_WIDTH_CM, DocumentOptions
from .operation import checkpoint

TITLE_FONT_SIZE_PT = 12
HEADER_GAP_CM = 1.0
BOOKMARK_PREFIX = "PureCodeFile"
FIELD_PAGE = "PAGE"
FIELD_PAGES = "NUMPAGES"


def _element(tag: str, **values) -> OxmlElement:
    """生成使用 WordprocessingML 命名空间的元素。"""
    item = OxmlElement(f"w:{tag}")
    for key, value in values.items():
        item.set(qn("w:" + key), str(value))
    return item


def _page_field(paragraph, field: str) -> None:
    """标准只读页码域，初值保证未更新域时不显示空白。"""
    item = _element("fldSimple", instr=f" {field} ", dirty="true")
    run = _element("r")
    value = _element("t")
    value.text = "1"
    run.append(value)
    item.append(run)
    paragraph._p.append(item)


class WordFormat:
    """单份文档的样式对象，保留当前项目的排版选项和文件编号。"""

    def __init__(self, options: DocumentOptions, project: str) -> None:
        self.options = options
        self.project = project

    def setup(self, document, paths: list[str]) -> None:
        """设置页面、文档元数据、标题与可选的独立目录页。"""
        self._page(document.sections[0])
        title = self.options.title(self.project)
        document.core_properties.title = title[:255]
        if self.options.project_title:
            document.add_heading(title, level=0)
        if self.options.contents and paths:
            self._contents(document, paths)

    def _page(self, section) -> None:
        options = self.options
        section.page_width = Cm(PAGE_WIDTH_CM)
        section.page_height = Cm(PAGE_HEIGHT_CM)
        section.left_margin = Cm(options.margin_left)
        section.right_margin = Cm(options.margin_right)
        section.top_margin = Cm(options.margin_top)
        section.bottom_margin = Cm(options.margin_bottom)
        section.header_distance = Cm(min(HEADER_GAP_CM, options.margin_top / 2))
        section.footer_distance = Cm(min(HEADER_GAP_CM, options.margin_bottom / 2))
        if options.header:
            section.header.paragraphs[0].add_run(options.expand(options.header, self.project))
        if options.footer or options.page_numbers:
            self._footer(section)

    def _footer(self, section) -> None:
        paragraph = section.footer.paragraphs[0]
        # 默认 Footer 样式带居中制表位，会使首个 Tab 不能到达右边距。
        paragraph.style = "Normal"
        paragraph.paragraph_format.space_after = Pt(0)
        paragraph.add_run(self.options.expand(self.options.footer, self.project))
        if self.options.page_numbers:
            width = PAGE_WIDTH_CM - self.options.margin_left - self.options.margin_right
            stops = paragraph.paragraph_format.tab_stops
            stops.clear_all()
            stops.add_tab_stop(Cm(width), WD_TAB_ALIGNMENT.RIGHT)
            paragraph.add_run("\t")
            _page_field(paragraph, FIELD_PAGE)
            paragraph.add_run(" / ")
            _page_field(paragraph, FIELD_PAGES)

    def _contents(self, document, paths: list[str]) -> None:
        """目录以有序文件名和内部锚点组成，无需在 Word 手动更新目录域。"""
        document.add_heading(self.options.contents_title, level=1)
        for index, path in enumerate(paths, 1):
            checkpoint()
            row = document.add_paragraph()
            link = _element("hyperlink", anchor=f"{BOOKMARK_PREFIX}{index}")
            link.append(row.add_run(f"{index}.  {path}")._r)
            row._p.append(link)
        document.add_page_break()

    def start_file(self, document, index: int, path: str) -> None:
        """为文件添加可选标题。隐藏标题时书签直接指向首行。"""
        if self.options.file_titles:
            heading = document.add_heading("", level=1)
            heading.add_run(path).font.size = Pt(TITLE_FONT_SIZE_PT)
            if self.options.contents:
                self.anchor(heading, index)

    @staticmethod
    def anchor(paragraph, index: int) -> None:
        """为当前段落生成稳定书签，不把任意文件名写成 XML 标识符。"""
        start = _element("bookmarkStart", id=index, name=f"{BOOKMARK_PREFIX}{index}")
        end = _element("bookmarkEnd", id=index)
        paragraph._p.insert(1 if paragraph._p.pPr is not None else 0, start)
        paragraph._p.append(end)

    def style_code(self, paragraph, run) -> None:
        """同时指定西文与东亚字体，保留空白和逐行段落。"""
        paragraph.paragraph_format.space_before = Pt(0)
        paragraph.paragraph_format.space_after = Pt(0)
        paragraph.paragraph_format.line_spacing = self.options.line_spacing
        run.font.name = self.options.font
        run.font.size = Pt(self.options.font_size)
        run.font.element.rPr.rFonts.set(qn("w:eastAsia"), self.options.font)
