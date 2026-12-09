"""复制计划必须保持树与依赖结构、独立填报，并且清空操作只影响副本。"""
from uuid import uuid4

import pytest


@pytest.fixture
def copy_source(client, admin_headers):
    def post(path, data):
        result = client.post('/api' + path, headers=admin_headers, json=data)
        assert result.status_code == 200, result.text
        return result.json()
    machines = client.get('/api/customer-status', headers=admin_headers).json()
    owner = client.get('/api/auth/me', headers=admin_headers).json()['id']
    department = post('/resource-groups', {'code': 'copy-d-' + uuid4().hex[:8], 'name': '复制验证部门', 'kind': 'dept'})
    group = post('/resource-groups', {'code': 'copy-' + uuid4().hex[:8], 'name': '复制验证组', 'kind': 'pl', 'parent_id': department['id']})
    plan = post('/wbs/plans', {'name': '机台 A 调试', 'kind': 'machine', 'machine_status_id': machines[0]['id'],
                               'owner_user_id': owner, 'description': '调试计划说明'})
    def add(name, parent=None, **values):
        detail = post(f"/wbs/plans/{plan['id']}/items", {'name': name, 'parent_id': parent, **values})
        return next(row for row in detail['items'] if row['name'] == name)
    root = add('调试阶段', current_progress='<p>阶段已经启动</p>')
    branch = add('设备验证', root['id'], deliverable='验证报告', dod='满足验收标准', remark='保留范围说明')
    first = add('环境准备', branch['id'], man_days=2, progress_pct=100, owner_user_id=owner, group_id=group['id'],
                planned_start='2026-12-01', planned_end='2026-12-02', current_progress='<p><b>环境已就绪</b></p>')
    second = add('功能验证', branch['id'], man_days=4, progress_pct=50, status='进行中', current_progress='<p>验证进行中</p>',
                 issues_risks=[{'kind': '风险', 'description': '现场窗口需要协调', 'owner': '验证责任人',
                    'progress': '已协调窗口', 'raised_on': '2026-12-01', 'resolved_on': '2026-12-02'}])
    third = add('验收交付', root['id'], man_days=2, status='不涉及', predecessor='旧前置说明')
    for target, refs in [(second, [first['id']]), (third, [first['id'], second['id']])]:
        response = client.put(f"/api/wbs/items/{target['id']}", headers=admin_headers, json={'predecessor_ids': refs})
        assert response.status_code == 200, response.text
    source = client.get(f"/api/wbs/plans/{plan['id']}", headers=admin_headers).json()
    yield source, machines[1]['id']
    client.delete(f"/api/wbs/plans/{plan['id']}", headers=admin_headers)
    client.delete(f"/api/resource-groups/{group['id']}", headers=admin_headers)
    client.delete(f"/api/resource-groups/{department['id']}", headers=admin_headers)


@pytest.mark.parametrize('clear_progress,clear_issues', [(False, False), (True, False), (False, True), (True, True)])
def test_copy_rebinds_tree_and_dependencies_and_obeys_options(client, admin_headers, copy_source, clear_progress, clear_issues):
    source, machine = copy_source
    result = client.post(f"/api/wbs/plans/{source['id']}/copy", headers=admin_headers, json={
        'name': '  机台 B 独立调试  ', 'machine_status_id': machine,
        'clear_progress': clear_progress, 'clear_issues_risks': clear_issues})
    assert result.status_code == 200, result.text
    copied = result.json()
    try:
        assert copied['name'] == '机台 B 独立调试'
        assert copied['machine_status_id'] == machine and copied['special_id'] is None
        assert copied['owner_user_id'] == source['owner_user_id']
        assert copied['description'] == source['description']
        assert copied['version'] == copied['tree_version'] == 0
        assert copied['row_count'] == source['row_count'] == 5
        original_rows = {row['id']: row for row in source['items']}
        pairs = list(zip(source['items'], copied['items']))
        mapping = {old['id']: new['id'] for old, new in pairs}
        assert set(mapping).isdisjoint(mapping.values())
        for old, new in pairs:
            assert new['code'] == old['code'] and new['depth'] == old['depth']
            assert new['parent_id'] == mapping.get(old['parent_id'])
            for key in ('name', 'deliverable', 'dod', 'predecessor', 'owner_user_id', 'owner', 'group_id', 'owner_group',
                        'planned_start', 'planned_end', 'man_days', 'remark', 'sort_order'):
                assert new[key] == old[key], key
            assert new['current_progress'] == ('' if clear_progress else old['current_progress'])
            if new['is_leaf']:
                assert new['progress_pct'] == (0 if clear_progress else old['progress_pct'])
                assert new['status'] == ('未开始' if clear_progress else old['status'])
            assert new['issues_risks'] == ([] if clear_issues else old['issues_risks'])
            expected = [mapping[ref['id']] for ref in old['predecessors']]
            assert [ref['id'] for ref in new['predecessors']] == expected
            assert all(not ref['missing'] for ref in new['predecessors'])
        reread = client.get(f"/api/wbs/plans/{source['id']}", headers=admin_headers).json()
        assert reread == source, '复制不能修改原计划、原进展或版本号'
        assert copied['progress_pct'] == (0 if clear_progress else source['progress_pct'])
        leaf = next(row for row in copied['items'] if row['name'] == '环境准备')
        client.put(f"/api/wbs/items/{leaf['id']}", headers=admin_headers, json={'progress_pct': 25, 'current_progress': 'B 机台正在准备'})
        assert client.get(f"/api/wbs/plans/{source['id']}", headers=admin_headers).json()['items'] == source['items']
        client.delete(f"/api/wbs/plans/{source['id']}", headers=admin_headers)
        after_delete = client.get(f"/api/wbs/plans/{copied['id']}", headers=admin_headers).json()
        assert after_delete['row_count'] == 5
        assert all(ref['id'] not in original_rows for row in after_delete['items'] for ref in row['predecessors'])
    finally:
        client.delete(f"/api/wbs/plans/{copied['id']}", headers=admin_headers)


def test_copy_allows_empty_plan_and_changes_kind(client, admin_headers):
    special = client.post('/api/specials', headers=admin_headers, json={'name': '复制空计划'}).json()
    source = client.post('/api/wbs/plans', headers=admin_headers, json={'name': '空计划', 'special_id': special['id']}).json()
    machine = client.get('/api/customer-status', headers=admin_headers).json()[0]['id']
    response = client.post(f"/api/wbs/plans/{source['id']}/copy", headers=admin_headers,
        json={'name': '机台计划', 'kind': 'machine', 'machine_status_id': machine})
    assert response.status_code == 200, response.text
    copied = response.json()
    assert copied['items'] == [] and copied['kind'] == 'machine' and copied['special_id'] is None
    client.delete(f"/api/wbs/plans/{copied['id']}", headers=admin_headers)
    client.delete(f"/api/wbs/plans/{source['id']}", headers=admin_headers)
    client.delete(f"/api/specials/{special['id']}", headers=admin_headers)


@pytest.mark.parametrize('payload,status', [({'name': '   '}, 422), ({'name': 'x'*201}, 422),
    ({'name': '副本', 'machine_status_id': 999999}, 400), ({'name': '副本', 'kind': 'unknown'}, 422)])
def test_invalid_copy_does_not_create_partial_plan(client, admin_headers, copy_source, payload, status):
    source, _ = copy_source
    before = client.get('/api/wbs/plans', headers=admin_headers).json()
    response = client.post(f"/api/wbs/plans/{source['id']}/copy", headers=admin_headers, json=payload)
    assert response.status_code == status, response.text
    assert client.get('/api/wbs/plans', headers=admin_headers).json() == before


def test_missing_reference_blocks_copy_without_leaving_half_plan(client, admin_headers, copy_source):
    source, _ = copy_source
    prepare = next(row for row in source['items'] if row['name'] == '环境准备')
    deleted = client.request('DELETE', f"/api/wbs/items/{prepare['id']}", headers=admin_headers,
                             json={'tree_version': source['tree_version']})
    assert deleted.status_code == 200, deleted.text
    before = client.get('/api/wbs/plans', headers=admin_headers).json()
    result = client.post(f"/api/wbs/plans/{source['id']}/copy", headers=admin_headers, json={'name': '失效依赖副本'})
    assert result.status_code == 409 and '前置关联' in result.json()['detail']
    assert client.get('/api/wbs/plans', headers=admin_headers).json() == before


def test_copy_requires_login_but_allows_regular_users(client, admin_headers, copy_source):
    source, _ = copy_source
    assert client.post(f"/api/wbs/plans/{source['id']}/copy", json={'name': '匿名副本'}).status_code == 401
    assert client.post('/api/wbs/plans/999999/copy', headers=admin_headers, json={'name': '无来源'}).status_code == 404
    username = 'wbs-copy-' + uuid4().hex[:10]
    user = client.post('/api/users', headers=admin_headers, json={'username': username, 'password': 'TestCopy123!'}).json()
    login = client.post('/api/auth/login', json={'username': username, 'password': 'TestCopy123!'})
    headers = {'Authorization': 'Bearer ' + login.json()['access_token']}
    result = client.post(f"/api/wbs/plans/{source['id']}/copy", headers=headers, json={'name': '普通用户副本'})
    assert result.status_code == 200, result.text
    copied = result.json()
    assert all(row['current_progress'] == '' for row in copied['items'])
    assert all(row['issues_risks'] == [] for row in copied['items'])
    client.delete(f"/api/wbs/plans/{copied['id']}", headers=admin_headers)
    client.delete(f"/api/users/{user['id']}", headers=admin_headers)
