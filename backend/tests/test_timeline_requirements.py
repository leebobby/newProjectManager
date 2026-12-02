"""时间轴的需求范围与现有版本度量、构建合入清单保持一致。"""
from uuid import uuid4


def test_timeline_requirements_scope_change_exclusion_and_read_permissions(client, admin_headers):
    def post(path, data):
        r = client.post('/api' + path, json=data, headers=admin_headers)
        assert r.status_code == 200, r.text
        return r.json()
    key = uuid4().hex[:8]
    major = post('/major-versions', {'version_no': 'HOVER-' + key})
    a, b = [post('/release-versions', {'major_version_id': major['id'], 'version_no': 'HOVER-' + key + n}) for n in ['A', 'B']]
    ba, bb = [post('/iteration-versions', {'release_version_id': rv['id'], 'version_no': rv['version_no'] + 'B001'}) for rv in [a, b]]
    iteration = client.get('/api/annual-iterations?year=2071', headers=admin_headers).json()[0]
    base = {'iteration_id': iteration['id'], 'target_version_id': ba['id'], 'planned_version': ba['version_no']}
    domain = post('/iteration-requirements', dict(base, title='领域需求-' + key, ar_no='AR-' + key))
    product = post('/iteration-product-requirements', dict(base, title='产品需求-' + key))
    changed = post('/iteration-requirements', dict(base, title='已变更-' + key, progress_coding='已变更'))
    fallback = post('/iteration-requirements', {'iteration_id': iteration['id'], 'title': '文本回退-' + key})
    from database import SessionLocal
    import models
    with SessionLocal() as db:
        db.get(models.IterationRequirement, fallback['id']).planned_version = a['version_no']
        # 有 FK 时只信 FK，残留的相同文本不能把 B 的需求算给 A。
        foreign = models.IterationRequirement(iteration_id=iteration['id'], title='其他版本-' + key,
            target_version_id=bb['id'], planned_version=ba['version_no'])
        db.add(foreign); db.commit()
    def get(tier, vid):
        r = client.get('/api/version-requirements', headers=admin_headers, params={'tier': tier, 'version_id': vid})
        assert r.status_code == 200, r.text
        return r.json()
    result = get('release', a['id'])
    assert {r['id'] for r in result['domains']} == {domain['id'], fallback['id']}
    assert [r['id'] for r in result['products']] == [product['id']]
    assert result['changed']['domains'] == 1
    build = get('iteration', ba['id'])
    assert [r['id'] for r in build['domains']] == [domain['id']]
    assert build['domains'][0]['ar_no'] == 'AR-' + key
    assert get('release', b['id'])['domains'][0]['title'] == '其他版本-' + key
    assert client.get('/api/version-requirements', params={'version_id': a['id']}).status_code == 401
    assert client.get('/api/version-requirements', headers=admin_headers, params={'version_id': 99999999}).status_code == 404
    assert client.get('/api/version-requirements', headers=admin_headers, params={'version_id': a['id'], 'tier': 'major'}).status_code == 400
    for path, rows in [('/iteration-requirements', [domain, changed, fallback]), ('/iteration-product-requirements', [product])]:
        for row in rows: client.delete(f"/api{path}/{row['id']}", headers=admin_headers)
    client.delete(f"/api/major-versions/{major['id']}", headers=admin_headers)
