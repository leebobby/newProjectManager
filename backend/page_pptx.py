"""将网页的结构化表格、图表和版本几何转换为原生 PowerPoint 对象。"""
import io
import math
from typing import Literal

from pydantic import BaseModel, Field, model_validator
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION
from pptx.enum.shapes import MSO_SHAPE, MSO_CONNECTOR
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt
from pptx.oxml.xmlchemy import OxmlElement
from pptx.oxml.ns import qn

import pptx_utils as pu


class Cell(BaseModel):
    text: str = Field(default="", max_length=200000)
    color: str = Field(default="#303133", pattern=r"^#[0-9a-fA-F]{6}$")
    background: str = Field(default="#ffffff", pattern=r"^#[0-9a-fA-F]{6}$")
    bold: bool = False
    align: Literal["left", "center", "right"] = "left"


class Primitive(BaseModel):
    kind: Literal["line", "polyline", "polygon", "rect", "text"]
    x: float = Field(default=0, ge=-100000, le=100000)
    y: float = Field(default=0, ge=-100000, le=100000)
    w: float = Field(default=0, ge=0, le=100000)
    h: float = Field(default=0, ge=0, le=100000)
    points: list[tuple[float, float]] = Field(default_factory=list, max_length=2048)
    text: str = Field(default="", max_length=10000)
    fill: str | None = Field(default=None, pattern=r"^#[0-9a-fA-F]{6}$")
    stroke: str | None = Field(default=None, pattern=r"^#[0-9a-fA-F]{6}$")
    strokeWidth: float = Field(default=1, ge=0, le=100)
    fontSize: float = Field(default=12, ge=1, le=200)
    bold: bool = False
    round: bool = False
    dash: bool = False

    @model_validator(mode="after")
    def validate_points(self):
        if any(not all(math.isfinite(v) and abs(v) <= 100000 for v in p) for p in self.points):
            raise ValueError("图形坐标无效")
        if self.kind in ("line", "polyline", "polygon") and len(self.points) < 2:
            raise ValueError("线条缺少坐标")
        return self


class Series(BaseModel):
    name: str = Field(max_length=200)
    data: list[float | None] = Field(max_length=3000)
    color: str = Field(default="#4073ba", pattern=r"^#[0-9a-fA-F]{6}$")


class Element(BaseModel):
    kind: Literal["vector", "table", "chart"]
    x: float = Field(default=0, ge=0, le=100000)
    y: float = Field(default=0, ge=0, le=100000)
    w: float = Field(gt=0, le=100000)
    h: float = Field(gt=0, le=100000)
    primitives: list[Primitive] = Field(default_factory=list, max_length=10000)
    headers: list[Cell] = Field(default_factory=list, max_length=60)
    rows: list[list[Cell]] = Field(default_factory=list, max_length=10000)
    widths: list[float] = Field(default_factory=list, max_length=60)
    categories: list[str] = Field(default_factory=list, max_length=3000)
    series: list[Series] = Field(default_factory=list, max_length=100)
    chartType: Literal["line", "column", "stackedColumn"] = "line"
    yName: str = Field(default="", max_length=100)

    @model_validator(mode="after")
    def validate_structure(self):
        if self.kind == "table":
            if not self.headers or len(self.widths) != len(self.headers) or any(not math.isfinite(w) or w <= 0 for w in self.widths):
                raise ValueError("表格列宽与表头不匹配")
            if any(len(row) != len(self.headers) for row in self.rows):
                raise ValueError("表格数据列数不匹配")
        if self.kind == "chart" and (not self.categories or not self.series or any(len(s.data) != len(self.categories) or any(v is not None and not math.isfinite(v) for v in s.data) for s in self.series)):
            raise ValueError("图表分类与数值不匹配")
        return self


class NativePage(BaseModel):
    title: str = Field(max_length=120)
    width: float = Field(gt=0, le=100000)
    height: float = Field(gt=0, le=100000)
    elements: list[Element] = Field(min_length=1, max_length=8)
    notes: str = Field(default="", max_length=200000)
    notice: str = Field(default="", max_length=5000)

    @model_validator(mode="after")
    def single_table(self):
        if sum(e.kind == "table" for e in self.elements) > 1:
            raise ValueError("同页仅支持一张完整表格")
        return self


class NativeDeck(BaseModel):
    title: str = Field(min_length=1, max_length=80)
    slides: list[NativePage] = Field(min_length=1, max_length=150)


def _rgb(value):
    return RGBColor.from_string(value.lstrip("#"))


def _box(slide, text, x, y, w, h, size=11, color="#303133", bold=False):
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(max(.01, w)), Inches(max(.01, h)))
    tf = box.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.text = text
    for p in tf.paragraphs:
        p.space_before = p.space_after = Pt(0)
        for run in p.runs:
            pu._apply_run_font(run, size, bold, _rgb(color))
    return box


def _vector(slide, element, scale, x, y):
    for p in element.primitives:
        if p.kind == "text":
            _box(slide, p.text, x + p.x * scale, y + p.y * scale,
                 max(p.w, 1) * scale, max(p.h, p.fontSize * 1.25) * scale,
                 p.fontSize * scale * 72, p.fill or "#303133", p.bold)
            continue
        if p.kind in ("line", "polyline") and len(p.points) == 2:
            (a, b), (c, d) = p.points
            shape = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT,
                Inches(x + a * scale), Inches(y + b * scale), Inches(x + c * scale), Inches(y + d * scale))
        elif p.kind in ("line", "polyline", "polygon"):
            vertices = [(int(Inches(x + a * scale)), int(Inches(y + b * scale))) for a, b in p.points]
            builder = slide.shapes.build_freeform(*vertices[0])
            builder.add_line_segments(vertices[1:], close=p.kind == "polygon")
            shape = builder.convert_to_shape()
        else:
            shape = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE if p.round else MSO_SHAPE.RECTANGLE,
                Inches(x + p.x * scale), Inches(y + p.y * scale), Inches(max(.001, p.w * scale)), Inches(max(.001, p.h * scale)))
            if p.round:
                shape.adjustments[0] = .5
        if hasattr(shape, 'fill'):
            if p.fill:
                shape.fill.solid()
                shape.fill.fore_color.rgb = _rgb(p.fill)
            else:
                shape.fill.background()
        if p.stroke:
            shape.line.color.rgb = _rgb(p.stroke)
            shape.line.width = Pt(max(.2, p.strokeWidth * scale * 72))
            if p.dash:
                from pptx.enum.dml import MSO_LINE_DASH_STYLE
                shape.line.dash_style = MSO_LINE_DASH_STYLE.DASH
        else:
            shape.line.fill.background()
        if hasattr(shape, 'shadow'):
            shape.shadow.inherit = False


def _wrap(text, width, font, max_lines=7):
    capacity = max(1, (width - .12) * 72 / font * .88)
    parts, current, used, lines = [], "", 0, 1
    for char in text:
        size = pu._text_em_width(char)
        if char == "\n" or used + size > capacity:
            if lines >= max_lines:
                parts.append(current)
                current, lines = "", 1
            else:
                current += "\n"
                lines += 1
            used = 0
            if char == "\n":
                continue
        current += char
        used += size
    if current or not parts:
        parts.append(current)
    return parts


def _height(row, widths, font):
    lines = max(max(1, len(_wrap(cell.text, width, font, max_lines=10000)[0].split("\n"))) for cell, width in zip(row, widths))
    return max(.34, lines * font * 1.35 / 72 + .13)


def _table_layout(element, width, budget, font):
    widths = [width * w / sum(element.widths) for w in element.widths]
    header_h = _height(element.headers, widths, font + 1)
    max_lines = min(7, max(1, int((budget - header_h - .25) * 72 / (font * 1.35))))
    prepared = []
    for row in element.rows:
        pieces = [_wrap(cell.text, w, font, max_lines) for cell, w in zip(row, widths)]
        for index in range(max(map(len, pieces))):
            cells = []
            for col, (source, chunks) in enumerate(zip(row, pieces)):
                value = chunks[index] if index < len(chunks) else (chunks[0] if len(chunks) == 1 else "")
                if index and col == 0:
                    value = "（续）" + value
                cells.append(source.model_copy(update={"text": value}))
            prepared.append(cells)
    pages, current, used = [], [], header_h
    for row in prepared:
        h = _height(row, widths, font)
        if used + h > budget and current:
            pages.append(current)
            current, used = [], header_h
        current.append(row)
        used += h
    if current or not pages:
        pages.append(current)
    for index in range(len(pages) - 2, -1, -1):
        left, right = pages[index], pages[index + 1]
        left_h = sum(_height(row, widths, font) for row in left)
        right_h = sum(_height(row, widths, font) for row in right)
        while len(left) > 1:
            move = _height(left[-1], widths, font)
            if right_h + move + header_h > budget or abs(left_h - right_h - 2 * move) >= abs(left_h - right_h):
                break
            right.insert(0, left.pop())
            left_h -= move
            right_h += move
    return pages, widths, font, header_h


def _table_pages(element, width, budget):
    # 优先保持页数，在不新增分页的前提下增大字号；短表也能充分利用正文区域。
    first, last = (11, 14) if len(element.headers) <= 8 else (10, 12)
    best = _table_layout(element, width, budget, first)
    for font in range(first + 1, last + 1):
        candidate = _table_layout(element, width, budget, font)
        if len(candidate[0]) <= len(best[0]):
            best = candidate
    return best


def _table(slide, element, rows, widths, font, header_h, x, y):
    if not rows:
        rows = [[Cell(text="当前范围暂无记录" if i == 0 else "") for i in range(len(widths))]]
    heights = [header_h] + [_height(row, widths, font) for row in rows]
    table = slide.shapes.add_table(len(rows) + 1, len(widths), Inches(x), Inches(y), Inches(sum(widths)), Inches(sum(heights))).table
    pu._clear_table_style(table)
    for col, w in enumerate(widths):
        table.columns[col].width = Inches(w)
    for index, (row, height) in enumerate(zip([element.headers] + rows, heights)):
        table.rows[index].height = Inches(height)
        for col, data in enumerate(row):
            cell = table.cell(index, col)
            cell.text = data.text
            cell.fill.solid()
            cell.fill.fore_color.rgb = _rgb("#f2f2f2" if index == 0 else "#ffffff")
            pu._set_cell_border(cell, _rgb("#000000"))
            for edge in ("a:lnL", "a:lnR", "a:lnT", "a:lnB"):
                cell._tc.get_or_add_tcPr().find(qn(edge)).set("w", "12700")  # 1 pt 黑色实线
            cell.margin_left = cell.margin_right = Inches(.05)
            cell.margin_top = cell.margin_bottom = Inches(.04)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            cell.text_frame.word_wrap = True
            for p in cell.text_frame.paragraphs:
                p.alignment = {"left": PP_ALIGN.LEFT, "center": PP_ALIGN.CENTER, "right": PP_ALIGN.RIGHT}[data.align]
                p.space_before = p.space_after = Pt(0)
                p.line_spacing = 1.15
                for run in p.runs:
                    pu._apply_run_font(run, font + (1 if index == 0 else 0), data.bold or index == 0, _rgb("#000000"))


def _chart(slide, element, x, y, w, h):
    data = CategoryChartData()
    data.categories = element.categories
    for series in element.series:
        data.add_series(series.name, series.data)
    kind = {"line": XL_CHART_TYPE.LINE_MARKERS, "column": XL_CHART_TYPE.COLUMN_CLUSTERED,
            "stackedColumn": XL_CHART_TYPE.COLUMN_STACKED}[element.chartType]
    chart = slide.shapes.add_chart(kind, Inches(x), Inches(y), Inches(w), Inches(h), data).chart
    chart.has_legend = True
    chart.legend.position = XL_LEGEND_POSITION.TOP
    chart.legend.include_in_layout = False
    chart.font.name = "微软雅黑"
    chart.font.size = Pt(10)
    east_asian = chart.font._rPr.find(qn('a:ea'))
    if east_asian is None:
        east_asian = OxmlElement('a:ea')
        chart.font._rPr.append(east_asian)
    east_asian.set('typeface', '微软雅黑')
    chart_node = chart._chartSpace.find(qn('c:chart'))
    blanks = chart_node.find(qn('c:dispBlanksAs'))
    if blanks is None:
        blanks = OxmlElement('c:dispBlanksAs')
        chart_node.append(blanks)
    blanks.set('val', 'gap')
    for source, series in zip(element.series, chart.series):
        if element.chartType == "line":
            series.format.line.color.rgb = _rgb(source.color)
            series.format.line.width = Pt(1.6)
            series.marker.format.fill.solid()
            series.marker.format.fill.fore_color.rgb = _rgb(source.color)
            series.marker.format.line.color.rgb = _rgb(source.color)
        else:
            series.format.fill.solid()
            series.format.fill.fore_color.rgb = _rgb(source.color)
    if element.yName:
        chart.value_axis.has_title = True
        chart.value_axis.axis_title.text_frame.text = element.yName
        for p in chart.value_axis.axis_title.text_frame.paragraphs:
            for run in p.runs:
                pu._apply_run_font(run, 10, False, pu._MUTED)
    return chart


def build_native_deck(payload: NativeDeck):
    pres = pu._new_pres()
    for page in payload.slides:
        table = next((e for e in page.elements if e.kind == "table"), None)
        scale = 12.5 / page.width if table else min(12.5 / page.width, 5.75 / page.height)
        notice_h = 0 if not page.notice else min(1.5, .16 + math.ceil(pu._text_em_width(page.notice) / 75) * .19)
        top = 1.0 + notice_h
        table_y = top + (table.y * scale if table else 0)
        if table and table_y > 4.5:
            table_y = top
        if table:
            batches, widths, font, header_h = _table_pages(table, table.w * scale, 6.65 - table_y)
        else:
            batches = [None]
        for batch in batches:
            if len(pres.slides) >= 150:
                raise ValueError("导出超过 150 页，请缩小业务范围")
            slide = pres.slides.add_slide(pres.slide_layouts[6])
            pu._add_header(slide, page.title, "")
            pu._add_footer(slide, 1, 1)
            if page.notice:
                _box(slide, page.notice, .42, .98, 12.45, notice_h, 11, "#8a5b15")
            for element in page.elements:
                x, y = .42 + element.x * scale, top + element.y * scale
                if element.kind == "vector":
                    _vector(slide, element, scale, x, y + max(0, (5.75 - element.h * scale) / 2))
                elif element.kind == "table":
                    _table(slide, element, batch, widths, font, header_h, x, table_y)
                else:
                    _chart(slide, element, x, y, element.w * scale, 6.55 - y)
            if page.notes or page.notice:
                slide.notes_slide.notes_text_frame.text = "\n".join(filter(None, [page.notice, page.notes]))
    for index, slide in enumerate(pres.slides, 1):
        for shape in slide.shapes:
            if shape.name == "pptx-page-number":
                shape.text_frame.text = f"{index} / {len(pres.slides)}"
                pu._apply_run_font(shape.text_frame.paragraphs[0].runs[0], 9, False, pu._MUTED)
    output = io.BytesIO()
    pres.save(output)
    output.seek(0)
    return output
