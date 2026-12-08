"""综合汇报的可编辑版式，数据由 reports.collect_report 提供。"""
import io
import math
from datetime import date

from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Inches, Pt

import brand
import pptx_utils as pu


def _text(slide, value, x, y, w, h, size=16, bold=False, color=None):
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    frame = box.text_frame
    frame.word_wrap = True
    frame.margin_left = frame.margin_right = frame.margin_top = frame.margin_bottom = 0
    frame.text = str(value)
    for paragraph in frame.paragraphs:
        for run in paragraph.runs:
            pu._apply_run_font(run, size, bold, color or pu._TEXT)
    return box


def _slide(pres, title, subtitle):
    slide = pres.slides.add_slide(pres.slide_layouts[6])
    pu._add_header(slide, title, subtitle)
    pu._add_footer(slide, 1, 1)
    return slide


def _chunks(value, width, font, lines=5):
    """按显示宽度拆成续行；汇报明细保留全部文字。"""
    capacity = max(1, (width - 10 / 72) * 72 / font * 0.9)
    result, current, used, line_count = [], "", 0, 1
    for char in ("" if value is None else str(value)):
        char_width = pu._text_em_width(char)
        if char == "\n" or used + char_width > capacity:
            if line_count == lines:
                result.append(current)
                current, line_count = "", 1
            else:
                current += "\n"
                line_count += 1
            used = 0
            if char == "\n":
                continue
        current += char
        used += char_width
    if current or not result:
        result.append(current)
    return result


def _add_details(pres, table, stamp, previous=None):
    headers, ratios = table["headers"], table["ratios"]
    widths = pu._norm_widths(ratios, len(headers))
    font, rows, fewest_pages = 14, [], None
    candidates = (14,) if len(headers) == 2 else (14, 15, 16)
    for candidate in candidates:
        prepared = []
        for row in table["rows"]:
            columns = [_chunks(value, width, candidate) for value, width in zip(row, widths)]
            for part in range(max(map(len, columns))):
                # 短的标识列重复，长文本按块续写，同一条目跨页仍能识别。
                values = [col[part] if part < len(col) else (col[0] if len(col) == 1 else "") for col in columns]
                if part:
                    values[0] = "（续）" + values[0]
                prepared.append(values)
        pages = pu._paginate(prepared, widths, candidate,
                             pu._row_height_in(headers, widths, candidate + 1), 5.6)
        if fewest_pages is None:
            fewest_pages = len(pages)
        if len(pages) <= fewest_pages:
            font, rows = candidate, prepared
    height = pu._row_height_in(headers, widths, font + 1) + sum(pu._row_height_in(row, widths, font) for row in rows)
    reuse, top = None, 1.05
    if previous and rows and height < 2.7 and previous[1] + height + 0.6 < 6.65:
        reuse, top = previous[0], previous[1] + 0.55
        _text(reuse, table["title"], 0.4, top - 0.36, 12, 0.28, 15, bold=True)
    start = len(pres.slides)
    pu.add_table_slides(pres, table["title"], stamp, headers, rows, col_ratios=ratios,
                        light_cols={headers.index("风险灯")} if "风险灯" in headers else set(),
                        empty_note="当前导出范围暂无记录", font_size=font,
                        table_top_in=top, table_bottom_in=6.65, first_slide=reuse, balance_pages=True, simple_header=True)
    for slide in list(pres.slides)[start:]:
        if table["note"]:
            _text(slide, table["note"], 0.4, 0.88, 12.5, 0.14, size=8, color=pu._MUTED)
    slide = pres.slides[-1]
    tables = [shape for shape in slide.shapes if shape.has_table]
    bottom = max((shape.top + shape.height) / 914400 for shape in tables) if tables else 6.65
    return slide, bottom


def _chart(slide, kind, categories, series, x, y, w, h):
    data = CategoryChartData()
    data.categories = categories
    for name, values in series:
        data.add_series(name, values)
    chart = slide.shapes.add_chart(kind, Inches(x), Inches(y), Inches(w), Inches(h), data).chart
    chart.has_legend = True
    chart.legend.position = XL_LEGEND_POSITION.BOTTOM
    chart.legend.include_in_layout = False
    chart.font.name = pu._FONT_EA
    chart.font.size = Pt(11)
    for index, item in enumerate(chart.series):
        color = pu._c(brand.HEADER_TEXT if index == 0 else brand.MUTED)
        if kind == XL_CHART_TYPE.LINE:
            item.format.line.color.rgb = color
        else:
            item.format.fill.solid()
            item.format.fill.fore_color.rgb = color
    return chart


def _issue_charts(pres, panel, stamp, previous=None):
    project = panel["project"]
    dates = panel["dates"]
    compact = previous is not None and previous[1] < 3.65 and len(dates) > 1
    slide = previous[0] if compact else _slide(pres, f"{project} · 问题单库存与 DI 趋势", stamp)
    top = previous[1] + 0.35 if compact else 1.25
    height = 6.18 - top
    if len(dates) > 1:
        _chart(slide, XL_CHART_TYPE.LINE, dates, [("未闭环库存（条）", panel["total"])], 0.45, top, 6.1, height)
        _chart(slide, XL_CHART_TYPE.LINE, dates, [("DI（分）", panel["di"])], 6.7, top, 6.1, height)
        missing = [d for d, v in zip(dates, panel["di"]) if v is None]
        note = "最近至多 12 个实际采集日；库存与 DI 分开计量。"
        if missing:
            note += " DI 待回算日期：" + "、".join(missing)
        _text(slide, note, 0.5, 6.35, 12.3, 0.5, 11, color=pu._MUTED)
    else:
        _text(slide, "当前仅有一个采集时点，暂不生成趋势连线。", 0.8, 1.3, 11.6, 0.6, 18)
        if panel["severity"]:
            _chart(slide, XL_CHART_TYPE.COLUMN_CLUSTERED, list(panel["severity"]),
                   [("未闭环问题单（条）", list(panel["severity"].values()))], 0.6, 2.0, 12, 4.5)


def _version_timeline(pres, records, stamp):
    # 主干/分支使用水平箭头，B 构建从所属发布版本向下展开。
    major_ids = list(dict.fromkeys(r["major_id"] for r in records))
    for major_id in major_ids:
        nodes = [r for r in records if r["major_id"] == major_id]
        releases = [r for r in nodes if r.get("tier") == "release"]
        per_page = max(1, math.ceil(len(releases) / max(1, math.ceil(len(releases) / 5))))
        for start in range(0, len(releases), per_page):
            chunk = releases[start:start + per_page]
            build_sets = [[r for r in nodes if r.get("parent") == release["version"]] for release in chunk]
            page_count = max(1, max((math.ceil(len(items) / 4) for items in build_sets), default=1))
            for part in range(page_count):
                slide = _slide(pres, f"{nodes[0]['project']} · {nodes[0]['major']}", stamp)
                _text(slide, "发布版本", 0.45, 1.35, 1.3, 0.3, 14, bold=True)
                slot = 10.8 / per_page
                arrow_width = slot * len(chunk) - 0.25
                arrow = slide.shapes.add_shape(MSO_SHAPE.RIGHT_ARROW, Inches(0.55), Inches(2.15), Inches(arrow_width), Inches(0.12))
                arrow.fill.solid()
                arrow.fill.fore_color.rgb = pu._TEXT
                arrow.line.fill.background()
                arrow.shadow.inherit = False
                _text(slide, nodes[0]["line"], min(0.65 + arrow_width, 11.4), 1.98, 1.45, 0.6, 12)
                for index, (release, builds) in enumerate(zip(chunk, build_sets)):
                    x = 0.65 + index * slot
                    _text(slide, release["version"], x, 1.65, slot - 0.15, 0.4, 15, bold=True)
                    _text(slide, release["actual"] or release["planned"] or "未填写日期", x + 0.25, 2.35, slot - 0.4, 0.35, 11, color=pu._MUTED)
                    visible = builds[part * 4:(part + 1) * 4]
                    if not visible:
                        continue
                    stem = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(x + 0.08), Inches(2.2), Inches(0.012), Inches(0.95 + 0.7 * (len(visible) - 1)))
                    stem.fill.solid()
                    stem.fill.fore_color.rgb = pu._MUTED
                    stem.line.fill.background()
                    stem.shadow.inherit = False
                    for offset, build in enumerate(visible):
                        y = 3.05 + offset * 0.7
                        branch = slide.shapes.add_shape(MSO_SHAPE.RIGHT_ARROW, Inches(x + 0.08), Inches(y + 0.1), Inches(0.35), Inches(0.08))
                        branch.fill.solid()
                        branch.fill.fore_color.rgb = pu._MUTED
                        branch.line.fill.background()
                        branch.shadow.inherit = False
                        _text(slide, build["version"], x + 0.5, y - 0.08, slot - 0.55, 0.3, 11, bold=True)
                        _text(slide, build["actual"] or build["planned"] or "未填写日期", x + 0.5, y + 0.23, slot - 0.55, 0.28, 10, color=pu._MUTED)
                _text(slide, "保留每个项目最新两个大版本；B 版本从所属发布版本展开，日期实际优先。合入需求范围见后续明细。", 0.5, 6.5, 12, 0.4, 10, color=pu._MUTED)


def build_report(report):
    pres = pu._new_pres()
    stamp = f"数据生成于 {report['generated_at']}"
    if report.get("cover", True):
        cover = _slide(pres, "项目进展汇报", stamp)
        _text(cover, report["title"], 0.7, 1.3, 11.8, 1.2, 30, bold=True, color=pu._BRAND)
        _text(cover, "汇报人 " + (report["presenter"] or "未填写"), 0.75, 2.6, 11.6, 0.4, 18)
        labels = {"versions": "个大版本", "issues": "条未闭环问题单", "customers": "台机台", "specials": "个专项", "risks": "条风险 / 事务", "domains": "个领域"}
        for index, section in enumerate(report["sections"]):
            y = 3.3 + index * 0.57
            _text(cover, section["title"], 0.8, y, 6.6, 0.4, 18, bold=True)
            _text(cover, f"{section['count']} {labels[section['key']]}", 8.0, y, 4.4, 0.4, 18)
    ordered = sorted(report["sections"], key=lambda item: item["key"] == "domains")
    for section in ordered:
        if section["key"] == "versions":
            _version_timeline(pres, section["timeline"], stamp)
        if section["key"] == "issues":
            for index, panel in enumerate(section["panels"]):
                previous = _add_details(pres, section["tables"][index * 3], stamp)
                _issue_charts(pres, panel, stamp, previous)
                _add_details(pres, section["tables"][index * 3 + 2], stamp)
                _add_details(pres, section["tables"][index * 3 + 1], stamp)
        else:
            previous = None
            for table in section["tables"]:
                previous = _add_details(pres, table, stamp, previous)
    # 表格局部分页使用统一全局页码，避免跨模块出现重复的 1 / N。
    total = len(pres.slides)
    for index, slide in enumerate(pres.slides, 1):
        for shape in slide.shapes:
            if shape.name == "pptx-page-number":
                frame = shape.text_frame
                frame.text = f"{index} / {total}"
                pu._apply_run_font(frame.paragraphs[0].runs[0], 9, False, pu._MUTED)
    buf = io.BytesIO()
    pres.save(buf)
    buf.seek(0)
    return buf
