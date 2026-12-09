"""周报按真实 MIME 解码验证中文、富文本、表格和 CID 图片，不搜索邮件原始编码字节。"""
import io
from email import policy
from email.parser import BytesParser
from html.parser import HTMLParser

import pytest
from PIL import Image


def _parse(raw):
    assert raw.isascii(), '邮件传输字节应为 ASCII，中文按 MIME UTF-8 编码'
    assert b'\n' not in raw.replace(b'\r\n', b''), '邮件使用 CRLF，不混入裸 LF'
    assert b'\r' not in raw.replace(b'\r\n', b'')
    assert max(map(len, raw.split(b'\r\n'))) <= 998
    msg = BytesParser(policy=policy.default).parsebytes(raw)
    assert msg.get_content_type() == 'multipart/alternative'
    assert msg['X-Unsent'] == '1'
    assert len(msg.get_all('MIME-Version')) == 1
    assert all(not part.defects for part in msg.walk())
    for part in msg.walk():
        if not part.is_multipart():
            assert part['Content-Transfer-Encoding'] == 'base64'
            if part.get_content_maintype() == 'text':
                assert part.get_content_charset() == 'utf-8'
    return msg


@pytest.mark.parametrize('with_image', [False, True])
def test_eml_round_trips_long_chinese_headers_bodies_and_inline_image(client, with_image):
    from routers.specials import _build_eml
    import models
    subject = '【专项周报】中文与符号验证：' + '性能稳定性验证' * 24
    text = '张三：本周已完成第一轮验证，继续跟踪风险。\n符号：± μm ≤ ≥ 🟢 🙂\n' + '中文长行不会乱码' * 200
    html = '<html><body><p><strong>当前进展</strong>：完成中文验证 ± μm</p><table border="1"><tr><td>风险与措施</td></tr></table>'
    images = []
    image = io.BytesIO()
    if with_image:
        Image.new('RGB', (8, 8), 'blue').save(image, format='PNG')
        images = [{'cid': 'verify@special', 'data': image.getvalue(), 'subtype': 'png'}]
        html += '<img src="cid:verify@special">'
    html += '</body></html>'
    raw = _build_eml(models.Special(name='中文专项', owner='张三'), subject,
        '接收人 <reader@example.invalid>', '抄送人 <cc@example.invalid>', text, html, images)
    msg = _parse(raw)
    assert str(msg['Subject']) == subject
    assert msg['To'].addresses[0].display_name == '接收人'
    assert msg['Cc'].addresses[0].display_name == '抄送人'
    plain = msg.get_body(preferencelist=('plain',)).get_content()
    rich = msg.get_body(preferencelist=('html',)).get_content()
    assert plain.replace('\r\n', '\n').rstrip('\n') == text
    assert rich.replace('\r\n', '\n').rstrip('\n') == html
    if with_image:
        related = next(p for p in msg.walk() if p.get_content_type() == 'multipart/related')
        assert related.get_param('type') == 'text/html'
        assert related.get_param('start') == related.get_payload(0)['Content-ID']
        part = next(p for p in msg.walk() if p.get_content_type() == 'image/png')
        assert part['Content-ID'] == '<verify@special>'
        assert part.get_content_disposition() == 'inline'
        assert part.get_payload(decode=True) == image.getvalue()


class Tags(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags = []
    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))


def test_exported_eml_keeps_saved_rich_sections_and_mail_client_fallbacks(client, admin_headers):
    import json
    created = client.post('/api/specials', headers=admin_headers, json={
        'name': '中文周报格式验证', 'owner': '张三', 'email_to': 'reader@example.invalid'})
    assert created.status_code == 200
    sid = created.json()['id']
    try:
        version = client.get(f'/api/specials/{sid}', headers=admin_headers).json()['content']['version']
        response = client.put(f'/api/specials/{sid}/content', headers=admin_headers, json={
            'version': version,
            'goal': '<p><b>验证目标</b>：提升稳定性</p><ul><li>覆盖主要工况</li></ul>',
            'progress_summary': '<p><span style="color:#ff0000">待复核的现场进展</span></p>',
            'milestones_json': json.dumps([{'name': '完成回归', 'date': '2026-12-18', 'status': 'in_progress'}]),
            'extra_grids_json': json.dumps([{'gid': 'eml-grid', 'kind': 'grid', 'title': '本周点灯', 'headers': ['任务', '状态'],
                'colTypes': ['text', 'light'], 'rows': [[{'text': '现场回归'}, {'text': '绿'}]]}], ensure_ascii=False),
        })
        assert response.status_code == 200, response.text
        for kind, body in [('tasks', {'content': '<b>联调事务</b>', 'progress': '首轮验证通过', 'owner': '李四', 'workload': 2}),
                           ('risks', {'content': '现场资源冲突', 'progress': '已安排备用资源', 'owner': '王五'})]:
            result = client.post(f'/api/specials/{sid}/{kind}', headers=admin_headers, json=body)
            assert result.status_code == 200, result.text
        exported = client.post(f'/api/specials/{sid}/report.eml', headers=admin_headers,
            json={'subject': '【周报】中文主题与富文本', 'body': '人工补充的纯文本备注：下一步继续验证。'})
        assert exported.status_code == 200, exported.text
        assert exported.headers['content-type'].startswith('message/rfc822')
        msg = _parse(exported.content)
        assert str(msg['Subject']) == '【周报】中文主题与富文本'
        assert '人工补充的纯文本备注' in msg.get_body(preferencelist=('plain',)).get_content()
        rich = msg.get_body(preferencelist=('html',)).get_content()
        for text in ['中文周报格式验证', '<b>验证目标</b>', '<ul>', '首轮验证通过', '现场资源冲突', '备用资源', '现场回归', '2026-12-18']:
            assert text in rich, text
        assert 'color:#ff0000' in rich.replace(' ', '')
        parser = Tags();parser.feed(rich)
        tables = [attrs for tag, attrs in parser.tags if tag == 'table' and attrs.get('role') != 'presentation']
        assert len(tables) >= 4
        assert all(t['border'] == '1' and t['width'] == '100%' and t['cellspacing'] == '0' for t in tables)
        assert any(tag == 'td' and attrs.get('bgcolor') == '#4073BA' for tag, attrs in parser.tags)
        assert 'linear-gradient' not in rich
        assert '<!--[if mso]>' in rich and 'Microsoft YaHei' in rich
        assert 'charset=utf-8' in rich
    finally:
        client.delete(f'/api/specials/{sid}', headers=admin_headers)
