"""DOCX 排版、目录、标准页码域和行宽估计。"""

from zipfile import ZipFile

import pytest
from docx import Document
from docx.shared import Cm, Pt

from pure_code.function.document_exporter import DocxExporter, FileBlock
from pure_code.function.document_options import DocumentOptions, compact_template
from pure_code.function.layout_estimate import LineMetrics

BLOCKS = [FileBlock("甲/one.py", "x = 1"), FileBlock("b.js", "let width = 2;")]


@pytest.mark.parametrize("file_titles", [True, False])
def test_word_template(tmp_path, file_titles):
    """回读 Word 结构和 OOXML，检查内部锚点、页码域、标题开关。"""
    options = DocumentOptions.parse({
        "software": "示例", "version": "v2", "header": "{name} {version} · {project}",
        "footer": "Review", "page_numbers": True, "file_titles": file_titles, "contents": True,
        "font": "Courier New", "font_size": 11.5, "line_spacing": 1.25, "margin_left": 1.6,
    })
    path = tmp_path / "out.docx"
    DocxExporter().write(path, "Demo", BLOCKS, options=options)
    document = Document(path)
    texts = [p.text for p in document.paragraphs]
    assert texts[:4] == ["示例 v2", "文件目录", "1.  甲/one.py", "2.  b.js"]
    assert ("甲/one.py" in texts) == file_titles and texts[-1] == BLOCKS[-1].code
    assert document.sections[0].header.paragraphs[0].text == "示例 v2 · Demo"
    assert document.sections[0].left_margin.cm == pytest.approx(1.6, abs=0.002)
    assert document.paragraphs[-1].paragraph_format.line_spacing == 1.25
    run = document.paragraphs[-1].runs[0]
    assert run.font.name == options.font and run.font.size == Pt(11.5)
    _assert_xml(path)


def _assert_xml(path):
    with ZipFile(path) as content:
        body = content.read("word/document.xml").decode()
        footer = content.read("word/footer1.xml").decode()
    for index in (1, 2):
        assert f'w:anchor="PureCodeFile{index}"' in body
        assert f'w:name="PureCodeFile{index}"' in body
    assert "Review" in footer and 'w:instr=" PAGE "' in footer and 'w:instr=" NUMPAGES "' in footer


def test_no_titles_and_placeholders(tmp_path):
    """关闭项目标题和路径标题时只写正文，未知占位符按字面显示。"""
    path = tmp_path / "out.docx"
    template = DocumentOptions.parse({"project_title": False, "file_titles": False, "header": "{name} {x.y}"})
    DocxExporter().write(path, "Project", BLOCKS, options=template)
    doc = Document(path)
    assert [p.text for p in doc.paragraphs] == [block.code for block in BLOCKS]
    assert doc.sections[0].header.paragraphs[0].text == "Project {x.y}"
    assert doc.sections[0].page_width == pytest.approx(Cm(21), abs=640)


@pytest.mark.parametrize("payload", [
    [], {"font_size": True}, {"margin_left": 7}, {"line_spacing": float("nan")},
    {"font": ""}, {"software": "invalid\0"}, {"version": "\nNew"}, {"foo": "unknown"},
    {"page_numbers": 1}, {"font_size": 999}, {"footer": "abc\tdef"},
])
def test_bad_template(payload):
    """错误模板在创建文件前拒绝。"""
    with pytest.raises(ValueError):
        DocumentOptions.parse(payload)


def test_estimate_counts_wide_text_and_respects_layout():
    """相同逻辑行数的长行文件估算高度更大，紧凑模板可装入更多代码。"""
    metrics = LineMetrics()
    metrics.add("x.py", "x = 1\n\n" + "文" * 80 + "\n")
    normal = metrics.estimate(DocumentOptions())
    assert normal.nonempty == 2 and normal.wrapped == 1 and normal.examples == (("x.py", 3),)
    short = LineMetrics()
    long = LineMetrics()
    short.add("one", "\n".join(["x = 42"] * 240))
    long.add("two", "\n".join(["x" * 160] * 240))
    assert long.estimate(DocumentOptions()).pages > short.estimate(DocumentOptions()).pages
    assert short.estimate(DocumentOptions()).pages > short.estimate(compact_template()).pages
    assert LineMetrics().estimate(DocumentOptions()).pages == 0
