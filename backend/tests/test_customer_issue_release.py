"""客户问题选择发布版本：兼容旧大版本，导出与存档使用同一显示值。"""
import importlib.util
import io
from pathlib import Path
from uuid import uuid4


def test_release_version_roundtrip_clear_export_import_and_archive(client, admin_headers, machine_id):
    def post(path, data):
        r = client.post('/api' + path, headers=admin_headers, json=data)
        assert r.status_code == 200, r.text
        return r.json()
    key = uuid4().hex[:8]
    customer = post('/customers', {'code': 'REL-C-' + key})
    machine_id = post('/customer-status', {'machine_id': 'REL-M-' + key, 'battlefield': customer['code'], 'current_stage': '验证', 'customer_status': '跟进'})['id']
    project = post('/roadmap/projects', {'name': '发布版本-' + key})
    major = post('/major-versions', {'project_id': project['id'], 'version_no': 'SPC120-' + key})
    release = post('/release-versions', {'major_version_id': major['id'], 'version_no': 'SPC121-' + key})
    issue = post('/customer-issues', {'machine_status_id': machine_id, 'description': '发布合入-' + key,
                                    'merge_release_version_id': release['id']})
    assert issue['merge_release_version_id'] == release['id']
    assert issue['merge_major_version_id'] is None
    assert release['version_no'] in issue['merge_version']
    assert major['version_no'] in issue['merge_version']
    rows = client.get('/api/customer-issues', headers=admin_headers).json()
    assert next(r for r in rows if r['id'] == issue['id'])['merge_release_version_id'] == release['id']
    invalid = client.put(f"/api/customer-issues/{issue['id']}", headers=admin_headers,
        json={'version': issue['version'], 'merge_release_version_id': 99999999})
    assert invalid.status_code == 400
    # Excel 末列带项目、大版本和发布版本，原样导入不会误选到同号的其他项目。
    from openpyxl import load_workbook
    response = client.get('/api/customer-issues/export.xlsx', headers=admin_headers)
    book = load_workbook(io.BytesIO(response.content))
    assert book.active.cell(1, book.active.max_column).value == '合入版本'
    assert any(row[-1] == issue['merge_version'] for row in book.active.iter_rows(values_only=True))
    # 使用真实导出文件回导，并确认新记录保存到发布版本字段。
    from openpyxl import Workbook
    subset = Workbook(); sheet = subset.active
    sheet.append([c.value for c in book.active[1]])
    for row in book.active.iter_rows(min_row=2, values_only=True):
        if issue['description'] in row: sheet.append(row)
    blob = io.BytesIO(); subset.save(blob)
    imported = client.post('/api/customer-issues/import', headers=admin_headers,
        files={'file': ('issues.xlsx', blob.getvalue(), 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')})
    assert imported.status_code == 200, imported.text
    matches = [r for r in client.get('/api/customer-issues', headers=admin_headers).json() if r['description'] == issue['description']]
    assert len(matches) >= 2 and all(r['merge_release_version_id'] == release['id'] for r in matches)
    # 留档后修改当前记录，旧档依然保留当时发布版本。
    archived = post('/archives', {'kind': 'customer', 'ref_id': customer['id']})
    clear = client.put(f"/api/customer-issues/{issue['id']}", headers=admin_headers,
        json={'version': issue['version'], 'merge_release_version_id': None})
    assert clear.status_code == 200 and clear.json()['merge_version'] == ''
    assert release['version_no'] in client.get(f"/api/archives/{archived['id']}/view", headers=admin_headers).text
    # 老记录保持原大版本，重新选择发布版本后清掉旧 ID；清空不能回退到旧值。
    legacy = post('/customer-issues', {'machine_status_id': machine_id, 'description': '历史合入-' + key,
                                     'merge_major_version_id': major['id']})
    assert legacy['merge_release_version_id'] is None and legacy['merge_major_version_id'] == major['id']
    updated = client.put(f"/api/customer-issues/{legacy['id']}", headers=admin_headers,
        json={'version': legacy['version'], 'merge_release_version_id': release['id']}).json()
    assert updated['merge_major_version_id'] is None and updated['merge_release_version_id'] == release['id']
    cleared = client.put(f"/api/customer-issues/{legacy['id']}", headers=admin_headers,
        json={'version': updated['version'], 'merge_release_version_id': None}).json()
    assert cleared['merge_version'] == '' and cleared['merge_major_version_id'] is None
    # 删除版本后仍能读取问题，外键置空。
    client.delete(f"/api/release-versions/{release['id']}", headers=admin_headers)
    rows = client.get('/api/customer-issues', headers=admin_headers).json()
    assert all(r['merge_release_version_id'] is None for r in rows if r['description'] == issue['description'])
    client.delete(f"/api/archives/{archived['id']}", headers=admin_headers)
    client.delete(f"/api/customer-status/{machine_id}", headers=admin_headers)
    client.delete(f"/api/customers/{customer['id']}", headers=admin_headers)
    client.delete(f"/api/major-versions/{major['id']}", headers=admin_headers)
    client.delete(f"/api/roadmap/projects/{project['id']}", headers=admin_headers)


def test_customer_release_migration_is_idempotent_and_preserves_legacy_id(client, tmp_path):
    import sqlalchemy as sa
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    source = Path(__file__).resolve().parents[1] / 'alembic/versions/0024_customer_issue_release.py'
    spec = importlib.util.spec_from_file_location('customer_release_migration', source)
    migration = importlib.util.module_from_spec(spec); spec.loader.exec_module(migration)
    engine = sa.create_engine('sqlite:///' + str(tmp_path / 'legacy.db'))
    with engine.begin() as conn:
        conn.exec_driver_sql('CREATE TABLE release_versions (id INTEGER PRIMARY KEY)')
        conn.exec_driver_sql('CREATE TABLE customer_issues (id INTEGER PRIMARY KEY, merge_major_version_id INTEGER, description TEXT)')
        conn.exec_driver_sql("INSERT INTO customer_issues VALUES (1,7,'历史问题')")
        with Operations.context(MigrationContext.configure(conn)):
            migration.upgrade(); migration.upgrade()
        assert conn.exec_driver_sql('SELECT merge_major_version_id, merge_release_version_id, description FROM customer_issues').one() == (7, None, '历史问题')
        with Operations.context(MigrationContext.configure(conn)):
            migration.downgrade()
        assert conn.exec_driver_sql('SELECT merge_major_version_id FROM customer_issues').scalar_one() == 7
