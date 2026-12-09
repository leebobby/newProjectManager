"""原生导出必须含可编辑表格、文字、图形和图表，不能将整页保存为图片。"""
import io
import zipfile

from pptx import Presentation
import pytest


def _cell(text, **kwargs):
    return dict(text=text, **kwargs)


def _table_page(rows=None):
    return dict(title='领域风险', width=1200, height=600, elements=[dict(kind='table', w=1200, h=600,
        headers=[_cell(x) for x in ['领域', '风险描述', '责任人', '当前进展', '计划解决时间']],
        widths=[140, 420, 140, 360, 140], rows=rows or [[_cell(x) for x in ['控制组', '资源排期冲突', '风险责任人', '协调验证环境，周五复核', '2026-12-18']]])])


def _post(client, headers, pages):
    response = client.post('/api/reports/editable.pptx', headers=headers, json={'title': '原始内容汇报', 'slides': pages})
    assert response.status_code == 200, response.text
    return response.content, Presentation(io.BytesIO(response.content))


def test_native_tables_risks_and_charts_remain_editable(client, admin_headers):
    chart = dict(title='问题单趋势', width=1200, height=540, elements=[dict(kind='chart', w=1200, h=540,
        chartType='line', yName='缺陷数', categories=['2026-12-01', '2026-12-02', '2026-12-03'],
        series=[dict(name='控制组', data=[12, None, 9], color='#4073ba')])])
    blob, deck = _post(client, admin_headers, [_table_page(), chart])
    assert len(deck.slides) == 2
    table = next(s.table for s in deck.slides[0].shapes if s.has_table)
    assert table.cell(0, 1).text == '风险描述'
    assert table.cell(1, 1).text == '资源排期冲突'
    assert table.cell(1, 2).text == '风险责任人'
    assert any(shape.has_chart for shape in deck.slides[1].shapes)
    for slide in deck.slides:
        assert all(shape.shape_type != 13 for shape in slide.shapes)
        for shape in slide.shapes:
            if shape.has_table:
                for row in shape.table.rows:
                    for cell in row.cells:
                        for p in cell.text_frame.paragraphs:
                            assert all(run.font.name == '微软雅黑' for run in p.runs)
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        assert not any(name.startswith('ppt/media/') for name in z.namelist())
        assert any(name.startswith('ppt/embeddings/') and name.endswith('.xlsx') for name in z.namelist())


def test_complete_version_diagram_is_one_editable_slide(client, admin_headers):
    shapes = []
    for index, major in enumerate(['SPC120', 'SPC130']):
        y = 100 + index * 180
        shapes.extend([dict(kind='polyline', points=[[20, y], [1100, y]], stroke='#000000', strokeWidth=3),
            dict(kind='polygon', points=[[1100, y-6], [1100, y+6], [1110, y]], fill='#000000'),
            dict(kind='text', x=1120, y=y-10, w=80, h=30, text=major, fill='#000000', fontSize=14)])
        for slot, release in enumerate([major + '-R1', major + '-R2', major + '-B001']):
            shapes.append(dict(kind='text', x=100+slot*260, y=y-30, w=150, h=25, text=release, fontSize=13))
    page = dict(title='完整版本图', width=1250, height=400, notes='SPC120-R1：SR-001 / 实际交付范围',
                elements=[dict(kind='vector', w=1250, h=400, primitives=shapes)])
    _, deck = _post(client, admin_headers, [page])
    assert len(deck.slides) == 1
    slide = deck.slides[0]
    text = ' '.join(s.text for s in slide.shapes if s.has_text_frame)
    assert 'SPC120' in text and 'SPC130' in text and 'SPC130-B001' in text
    assert not any(s.shape_type == 13 for s in slide.shapes)
    assert 'SR-001' in slide.notes_slide.notes_text_frame.text


def test_long_native_table_keeps_every_character_and_repeats_headers(client, admin_headers):
    body = '验证风险和处置进展' * 240 + '末尾风险结论完整保留'
    rows = [[_cell(v) for v in ['验证组', body, '责任人', '跟踪中', '2026-12-18']]]
    _, deck = _post(client, admin_headers, [_table_page(rows)])
    assert len(deck.slides) > 1
    all_text = ''
    for slide in deck.slides:
        table = next(s.table for s in slide.shapes if s.has_table)
        assert table.cell(0, 1).text == '风险描述'
        all_text += ''.join(row.cells[1].text for row in list(table.rows)[1:])
        assert sum(r.height for r in table.rows) + next(s.top for s in slide.shapes if s.has_table) < 6.67 * 914400
    assert all_text.replace('\n', '') == body


@pytest.mark.parametrize('bad', [
    dict(kind='table', w=100, h=100, headers=[_cell('风险')], rows=[], widths=[0]),
    dict(kind='chart', w=100, h=100, categories=['今天'], series=[dict(name='风险数', data=[1, 2])]),
    dict(kind='image', w=100, h=100, png='data:image/png;base64,xx'),
])
def test_native_payload_rejects_invalid_shapes(client, admin_headers, bad):
    response = client.post('/api/reports/editable.pptx', headers=admin_headers,
        json={'title': '验证', 'slides': [{'title': '验证', 'width': 100, 'height': 100, 'elements': [bad]}]})
    assert response.status_code == 422
