from datetime import date, timedelta
from uuid import uuid4

import pytest


@pytest.fixture
def scenario(client, admin_headers):
    def post(path, payload):
        r = client.post('/api' + path, headers=admin_headers, json=payload)
        assert r.status_code == 200, r.text
        return r.json()
    key = uuid4().hex[:10]
    customer = post('/customers', {'code': 'MV-' + key})
    project = post('/roadmap/projects', {'name': '机台版本-' + key})
    major = post('/major-versions', {'project_id': project['id'], 'version_no': 'MV-M-' + key})
    releases = [post('/release-versions', {'major_version_id': major['id'], 'version_no': f'MV-{key}-{i}'}) for i in range(3)]
    machine = post('/customer-status', {'machine_id': 'MV-' + key, 'battlefield': customer['code'], 'current_stage': 'Tier1',
                                      'customer_status': '现场验证', 'field_version': releases[0]['version_no']})
    issue = post('/customer-issues', {'machine_status_id': machine['id'], 'description': '关联问题', 'status': '待升级版本'})
    root = f"/api/machine-versions/{machine['id']}"
    def plan(index=1, **kwargs):
        payload = dict(release_version_id=releases[index]['id'], planned_date='2027-01-15', owner='现场责任人', issue_ids=[issue['id']])
        payload.update(kwargs)
        return post(f"/machine-versions/{machine['id']}/plans", payload)
    def detail():
        response = client.get(root, headers=admin_headers)
        assert response.status_code == 200, response.text
        return response.json()
    def result(p, outcome='成功', **kwargs):
        data = dict(version=p['version'], machine_version=detail()['machine']['version'], actual_date=date.today().isoformat(), result=outcome, note='实际执行')
        data.update(kwargs)
        return client.post(f"{root}/plans/{p['id']}/result", headers=admin_headers, json=data)
    yield dict(post=post, plan=plan, detail=detail, result=result, root=root, machine=machine, releases=releases, issue=issue, project=project, customer=customer, major=major)
    client.delete(f"/api/customer-status/{machine['id']}", headers=admin_headers)
    client.delete(f"/api/customers/{customer['id']}", headers=admin_headers)
    client.delete(f"/api/major-versions/{major['id']}", headers=admin_headers)
    client.delete(f"/api/roadmap/projects/{project['id']}", headers=admin_headers)


def test_old_current_version_has_no_invented_upgrade_or_online_state(scenario):
    s = scenario
    d = s['detail']()
    assert d['machine']['field_version'] == s['releases'][0]['version_no']
    assert d['machine']['network_status'] == '待确认'
    assert d['machine']['is_shipped'] is None
    assert d['history'] == [] and d['plans'] == []


def test_planning_edit_cancel_preserves_current_and_audit(client, admin_headers, scenario):
    s = scenario; p = s['plan']()
    assert s['detail']()['machine']['field_version'] == s['releases'][0]['version_no']
    changed = client.put(f"{s['root']}/plans/{p['id']}", headers=admin_headers, json={
        'release_version_id': s['releases'][2]['id'], 'planned_date': '2027-02-01', 'owner': '新责任人', 'version': p['version']})
    assert changed.status_code == 200, changed.text
    edited = changed.json()
    assert edited['version'] == p['version'] + 1
    assert edited['changes'][0]['old_date'] == '2027-01-15'
    assert edited['changes'][0]['new_date'] == '2027-02-01'
    assert edited['changes'][0]['at'].endswith('+08:00')
    assert client.post(f"{s['root']}/plans/{p['id']}/cancel", headers=admin_headers, json={'version': edited['version']}).status_code == 200
    assert s['detail']()['plans'][0]['status'] == '已取消'
    assert s['detail']()['history'] == []


def test_success_syncs_current_and_verify_does_not_close_issue(client, admin_headers, scenario):
    s = scenario; p = s['plan']()
    r = s['result'](p)
    assert r.status_code == 200, r.text
    d = s['detail']()
    assert d['machine']['field_version'] == s['releases'][1]['version_no']
    assert d['machine']['field_release_version_id'] == s['releases'][1]['id']
    assert d['machine']['version'] == s['machine']['version'] + 1
    assert d['history'][0]['actual_date'] == date.today().isoformat()
    assert d['history'][0]['verification'] == '待验证'
    assert d['issues'][0]['status'] == '待升级版本'
    assert s['result'](p).status_code == 409
    plan = d['plans'][0]
    assert client.post(f"{s['root']}/plans/{p['id']}/verify", headers=admin_headers, json={'version':plan['version']}).status_code == 200
    d = s['detail']()
    assert d['plans'][0]['status'] == '已完成'
    assert d['history'][0]['verification'] == '已通过'
    assert d['issues'][0]['status'] == '待升级版本'


def test_failure_preserves_current_and_records_attempt(scenario):
    s = scenario; p = s['plan']()
    assert s['result'](p, '失败').status_code == 200
    d = s['detail']()
    assert d['machine']['field_version'] == s['releases'][0]['version_no']
    assert d['history'][0]['status'] == '失败'
    assert d['plans'][0]['status'] == '升级失败'


def test_rollback_is_another_upgrade_not_deleted_history(scenario):
    s = scenario
    assert s['result'](s['plan']()).status_code == 200
    assert s['result'](s['plan'](0)).status_code == 200
    d = s['detail']()
    assert len(d['history']) == 2
    assert d['machine']['field_version'] == s['releases'][0]['version_no']
    assert d['history'][0]['from_version'] == s['releases'][1]['version_no']


def test_concurrent_plan_and_machine_updates_are_rejected(client, admin_headers, scenario):
    s = scenario; p = s['plan']()
    changed = client.put(f"/api/customer-status/{s['machine']['id']}", headers=admin_headers, json={'version':s['machine']['version'], 'customer_status':'并发变更'})
    assert changed.status_code == 200
    assert s['result'](p, machine_version=s['machine']['version']).status_code == 409
    assert s['detail']()['history'] == []
    assert s['result'](p).status_code == 200
    assert client.put(f"{s['root']}/plans/{p['id']}", headers=admin_headers, json={'version':p['version'], 'release_version_id':s['releases'][2]['id'], 'planned_date':'2027-02-01', 'owner':'责任人'}).status_code in (400,409)


def test_invalid_dates_and_foreign_issue_are_rejected(client, admin_headers, scenario):
    s = scenario; p = s['plan']()
    assert s['result'](p, actual_date=(date.today()+timedelta(days=3)).isoformat()).status_code == 400
    assert s['detail']()['history'] == []
    response = client.post(s['root']+'/plans', headers=admin_headers, json={'release_version_id':s['releases'][1]['id'], 'planned_date':'2027-01-01', 'owner':' ', 'issue_ids':[9999999]})
    assert response.status_code == 400
    assert client.post(s['root']+'/plans', headers=admin_headers, json={'release_version_id':s['releases'][1]['id'], 'planned_date':'2027-01-01', 'owner':'责任人', 'issue_ids':[9999999]}).status_code == 400


def test_direct_registration_is_not_actual_upgrade(client, admin_headers, scenario):
    s = scenario
    r = client.put(f"/api/customer-status/{s['machine']['id']}", headers=admin_headers, json={'version':s['machine']['version'], 'field_version':'历史自定义版本'})
    assert r.status_code == 200, r.text
    h = s['detail']()['history'][0]
    assert h['kind'] == 'correction' and h['actual_date'] == ''
    assert h['target_version'] == '历史自定义版本'


def test_distribution_counts_only_shipped_and_groups_by_major(client, admin_headers, scenario):
    s = scenario; s['plan']()
    params = {'customer':s['customer']['code']}
    assert client.get('/api/machine-versions/distribution',headers=admin_headers,params=params).json()['total'] == 0
    assert client.patch('/api/machine-versions/shipping', headers=admin_headers,json={'items':[{'id':s['machine']['id'],'version':0}],'is_shipped':True}).status_code == 200
    data = client.get('/api/machine-versions/distribution', headers=admin_headers, params=params).json()
    assert data['total'] == 1 and data['groups'][0]['version'] == s['major']['version_no']
    assert data['groups'][0]['key'] == f"major:{s['major']['id']}"
    m = s['detail']()['machine']
    assert m['network_status'] == '待确认'  # 发货统计独立于在网状态。
    assert client.put(f"/api/customer-status/{m['id']}", headers=admin_headers,json={'version':m['version'],'field_version':''}).status_code == 200
    data = client.get('/api/machine-versions/distribution', headers=admin_headers,params=params).json()
    assert data['total'] == 1 and data['known_count'] == 0 and data['groups'][0]['count'] == 1
    m = s['detail']()['machine']
    assert client.patch('/api/machine-versions/shipping', headers=admin_headers,json={'items':[{'id':m['id'],'version':m['version']}],'is_shipped':False}).status_code == 200
    assert client.get('/api/machine-versions/distribution', headers=admin_headers,params=params).json()['total'] == 0


def test_network_batch_conflict_rolls_back_all(client, admin_headers, scenario):
    s = scenario
    r = client.patch('/api/machine-versions/network',headers=admin_headers,json={'items':[{'id':s['machine']['id'],'version':0},{'id':99999999,'version':0}],'network_status':'在网'})
    assert r.status_code == 404
    assert s['detail']()['machine']['network_status'] == '待确认'


def test_deleted_release_keeps_version_snapshots(client, admin_headers, scenario):
    s = scenario; p = s['plan']()
    assert s['result'](p).status_code == 200
    assert client.delete(f"/api/release-versions/{s['releases'][1]['id']}",headers=admin_headers).status_code == 200
    d = s['detail']()
    assert d['machine']['field_version'] == s['releases'][1]['version_no']
    assert d['history'][0]['target_version'] == s['releases'][1]['version_no']


def test_read_requires_login_and_write_requires_admin(client, admin_headers, scenario):
    s = scenario
    assert client.get(s['root']).status_code == 401
    name = 'mv-normal-' + uuid4().hex[:8]
    r = client.post('/api/users',headers=admin_headers,json={'username':name,'password':'TestPass123!','role':'normal'})
    assert r.status_code == 200, r.text
    user = r.json()
    try:
        token = client.post('/api/auth/login',json={'username':name,'password':'TestPass123!'}).json()['access_token']
        h = {'Authorization':'Bearer '+token}
        assert client.get(s['root'],headers=h).status_code == 200
        assert client.get('/api/machine-versions/distribution',headers=h).status_code == 200
        assert client.post(s['root']+'/plans',headers=h,json={'release_version_id':s['releases'][1]['id'],'planned_date':'2027-01-01','owner':'普通用户'}).status_code == 403
        assert client.patch('/api/machine-versions/network',headers=h,json={'items':[{'id':s['machine']['id'],'version':0}],'network_status':'在网'}).status_code == 403
        assert client.patch('/api/machine-versions/shipping',headers=h,json={'items':[{'id':s['machine']['id'],'version':0}],'is_shipped':True}).status_code == 403
        assert client.put(f"/api/customer-status/{s['machine']['id']}",headers=h,json={'version':0,'is_shipped':True}).status_code == 403
    finally:
        client.delete(f"/api/users/{user['id']}",headers=admin_headers)


def test_same_version_names_in_different_projects_do_not_merge(client, admin_headers, scenario):
    s = scenario
    other = s['post']('/roadmap/projects', {'name':'另一项目-'+uuid4().hex[:8]})
    major = s['post']('/major-versions', {'project_id':other['id'],'version_no':'另一个大版本'})
    release = s['post']('/release-versions', {'major_version_id':major['id'],'version_no':s['releases'][0]['version_no']})
    try:
        p = s['plan']()
        response = client.put(f"{s['root']}/plans/{p['id']}",headers=admin_headers,json={'version':p['version'],'release_version_id':release['id'],'planned_date':'2027-01-01','owner':'责任人'})
        assert response.status_code == 200
        assert s['result'](response.json()).status_code == 200
        m = s['detail']()['machine']
        assert client.patch('/api/machine-versions/shipping',headers=admin_headers,json={'items':[{'id':m['id'],'version':m['version']}],'is_shipped':True}).status_code == 200
        data = client.get('/api/machine-versions/distribution',headers=admin_headers,params={'customer':s['customer']['code']}).json()
        assert data['groups'][0]['key'] == f"major:{major['id']}"
        assert data['groups'][0]['project_name'] == other['name']
        client.delete(f"/api/release-versions/{release['id']}",headers=admin_headers)
        data = client.get('/api/machine-versions/distribution',headers=admin_headers,params={'customer':s['customer']['code']}).json()
        assert data['groups'][0]['project_name'] == other['name']
    finally:
        client.delete(f"/api/major-versions/{major['id']}",headers=admin_headers)
        client.delete(f"/api/roadmap/projects/{other['id']}",headers=admin_headers)


def test_old_schema_migration_preserves_current_and_leaves_history_empty(client, tmp_path):
    import importlib.util
    from pathlib import Path
    import sqlalchemy as sa
    from alembic.operations import Operations
    from alembic.migration import MigrationContext
    source = Path(__file__).resolve().parents[1]/'alembic/versions/0025_machine_version_history.py'
    spec = importlib.util.spec_from_file_location('machine_migration',source)
    migration = importlib.util.module_from_spec(spec);spec.loader.exec_module(migration)
    engine = sa.create_engine('sqlite:///'+str(tmp_path/'old.db'))
    with engine.begin() as conn:
        conn.exec_driver_sql('CREATE TABLE release_versions (id INTEGER PRIMARY KEY)')
        conn.exec_driver_sql('CREATE TABLE customer_status (id INTEGER PRIMARY KEY, field_version TEXT)')
        conn.exec_driver_sql("INSERT INTO customer_status VALUES (1,'旧现场版本')")
        with Operations.context(MigrationContext.configure(conn)):
            migration.upgrade();migration.upgrade()
        assert conn.exec_driver_sql('SELECT field_version, network_status, field_release_version_id FROM customer_status').one() == ('旧现场版本','待确认',None)
        assert conn.exec_driver_sql('SELECT COUNT(*) FROM machine_version_records').scalar_one() == 0
    engine.dispose()


def test_shipping_aggregates_release_versions_and_keeps_unknowns(client, admin_headers, scenario):
    s = scenario
    extras = []
    def create(version, shipped, network):
        m = s['post']('/customer-status', {'machine_id':'SHIP-'+uuid4().hex[:10], 'battlefield':s['customer']['code'],
                'current_stage':'Tier1', 'customer_status':'测试', 'field_version':version,
                'is_shipped':shipped, 'network_status':network})
        extras.append(m['id'])
        return m
    try:
        assert client.put(f"/api/customer-status/{s['machine']['id']}",headers=admin_headers,json={'version':0,'is_shipped':True}).status_code == 200
        create(s['releases'][1]['version_no'],True,'已退网')
        create(s['releases'][2]['version_no'],False,'在网')
        create('无法匹配的自定义版本',True,'厂内')
        create('',True,'待确认')
        create(s['releases'][0]['version_no'],None,'在网')
        data = client.get('/api/machine-versions/distribution',headers=admin_headers,params={'customer':s['customer']['code']}).json()
        assert data['total'] == 4 and data['known_count'] == 2
        assert data['unconfirmed_count'] == 1
        assert len(data['groups']) == 2
        assert sum(g['count'] for g in data['groups']) == data['total']
        major = next(g for g in data['groups'] if g['key'] == f"major:{s['major']['id']}")
        assert major['count'] == 2
        assert next(g for g in data['groups'] if not g['version'])['count'] == 2
    finally:
        for mid in extras:
            client.delete(f'/api/customer-status/{mid}',headers=admin_headers)


def test_shipping_batch_conflict_rolls_back_and_current_major_matches(client, admin_headers, scenario):
    s = scenario
    response = client.patch('/api/machine-versions/shipping',headers=admin_headers,json={
        'items':[{'id':s['machine']['id'],'version':0},{'id':99999999,'version':0}], 'is_shipped':True})
    assert response.status_code == 404
    assert s['detail']()['machine']['is_shipped'] is None
    changed = client.put(f"/api/customer-status/{s['machine']['id']}",headers=admin_headers,json={
        'version':0,'is_shipped':True,'field_version':s['major']['version_no']})
    assert changed.status_code == 200, changed.text
    data = client.get('/api/machine-versions/distribution',headers=admin_headers,params={'customer':s['customer']['code']}).json()
    assert data['groups'][0]['key'] == f"major:{s['major']['id']}"
    response = client.patch('/api/machine-versions/shipping',headers=admin_headers,json={
        'items':[{'id':s['machine']['id'],'version':0}], 'is_shipped':False})
    assert response.status_code == 409
    assert s['detail']()['machine']['is_shipped'] is True


def test_shipping_migration_preserves_old_fields_and_backfills_major_snapshot(client, tmp_path):
    import importlib.util
    from pathlib import Path
    import sqlalchemy as sa
    from alembic.operations import Operations
    from alembic.migration import MigrationContext
    source = Path(__file__).resolve().parents[1]/'alembic/versions/0026_machine_shipping_major.py'
    spec = importlib.util.spec_from_file_location('shipping_migration',source)
    migration = importlib.util.module_from_spec(spec);spec.loader.exec_module(migration)
    engine = sa.create_engine('sqlite:///'+str(tmp_path/'shipping.db'))
    with engine.begin() as conn:
        conn.exec_driver_sql('CREATE TABLE major_versions (id INTEGER PRIMARY KEY, version_no TEXT)')
        conn.exec_driver_sql("INSERT INTO major_versions VALUES (4,'SPC120')")
        conn.exec_driver_sql('CREATE TABLE release_versions (id INTEGER PRIMARY KEY, major_version_id INTEGER)')
        conn.exec_driver_sql('INSERT INTO release_versions VALUES (8,4)')
        conn.exec_driver_sql('CREATE TABLE customer_status (id INTEGER PRIMARY KEY, field_version TEXT, network_status TEXT)')
        conn.exec_driver_sql("INSERT INTO customer_status VALUES (1,'SPC121','在网')")
        conn.exec_driver_sql('CREATE TABLE machine_version_records (id INTEGER PRIMARY KEY, release_version_id INTEGER, note TEXT)')
        conn.exec_driver_sql("INSERT INTO machine_version_records VALUES (2,8,'原有升级说明')")
        with Operations.context(MigrationContext.configure(conn)):
            migration.upgrade();migration.upgrade()
        assert conn.exec_driver_sql('SELECT field_version, network_status, is_shipped FROM customer_status').one() == ('SPC121','在网',None)
        assert conn.exec_driver_sql('SELECT major_version_id, major_version_no, note FROM machine_version_records').one() == (4,'SPC120','原有升级说明')
    engine.dispose()
