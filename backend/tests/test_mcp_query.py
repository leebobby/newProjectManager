"""Business coverage, true read-only access, permissions, and complete text reads."""
import json
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import pytest


@pytest.fixture(scope="module")
def data(client, tmp_path_factory):
    import models
    from auth import create_access_token, hash_password
    from database import SessionLocal
    from mcp_catalog import SOURCES
    from routers.config import _load
    from sqlalchemy import func

    key = "MCP-ALL-" + uuid4().hex[:8]
    directory = tmp_path_factory.mktemp("mcp-issue-files")
    original_cfg = _load()
    cfg = {**original_cfg, "issue_snapshot_dir": str(directory), "issue_report_path": "", "issue_api_projects": []}
    with SessionLocal() as db:
        before_ids = {spec.model: db.query(func.max(spec.model.id)).scalar() or 0 for spec in SOURCES.values()}
        admin = db.query(models.User).filter_by(username="admin").one()
        person = models.User(username=key, full_name="MCP普通用户", password_hash=hash_password("test-pass"), role="normal")
        customer = models.Customer(code=key)
        project = models.RoadmapProject(name=key)
        group = models.ResourceGroup(code=key, name=key, kind="domain")
        special = models.Special(slug=key, name=key, kind="special")
        iteration = models.AnnualIteration(year=2098, month=12, name=key)
        db.add_all([person, customer, project, group, special, iteration]); db.flush()
        major = models.MajorVersion(project_id=project.id, version_no=key + "-C00")
        machine = models.CustomerStatus(machine_id=key, battlefield=key, customer_id=customer.id, current_stage="验证", customer_status="进行中", is_shipped=True)
        db.add_all([major, machine]); db.flush()
        release = models.ReleaseVersion(major_version_id=major.id, version_no=key + "-SPC121")
        plan = models.WbsPlan(name=key, kind="machine", machine_status_id=machine.id, owner="张工")
        license = models.MachineLicense(machine_status_id=machine.id, tool_id=key, uuid="test-uuid", file_name="license.lic", file_path="private/path.lic")
        db.add_all([release, plan, license]); db.flush()
        build = models.IterationVersion(release_version_id=release.id, major_version_id=major.id, version_no=key + "-B001")
        product = models.IterationProductRequirement(iteration_id=iteration.id, project_id=project.id, req_no=key, title=key + "产品需求")
        requirement = models.IterationRequirement(iteration_id=iteration.id, project_id=project.id, req_no=key, ar_no=key + "-AR", title=key + "领域需求", owner="张工", progress_coding="开发中")
        root = models.WbsItem(plan_id=plan.id, name=key + "根任务", current_progress="<p>完整进展" + "中文✅" * 5000 + "</p>", issues_risks_json='[{"description":"风险详情"}]')
        content = models.SpecialContent(special_id=special.id, progress_summary=key + "专项富文本进展", extra_grids_json=json.dumps([{"text": "自定义分段"}], ensure_ascii=False))
        db.add_all([build, product, requirement, root, content]); db.flush()
        db.add_all([models.WbsItem(plan_id=plan.id, parent_id=root.id, name=key + f"任务{i:03}", owner="张工", man_days=2,
                                 status="已完成" if i < 60 else "进行中", progress_pct=100 if i < 60 else 25) for i in range(120)])
        db.add_all([models.SpecialTask(special_id=special.id, content=key + "事务", workload=n) for n in (1.5, 2.5)])
        db.add_all([models.SpecialRisk(special_id=special.id, content=key + "专项风险"),
                    models.DomainContent(group_id=group.id, recent_work=key + "领域进展"),
                    models.DomainRisk(domain_id=group.id, content=key + "领域风险", risk_level="高"),
                    models.IterationRequirementLink(product_req_id=product.id, domain_req_id=requirement.id),
                    models.MachineLicenseFile(license_id=license.id, file_version=1, file_name="old.lic", file_path="private/old.lic"),
                    models.HandbookCategory(name=key),
                    models.BusinessTrip(user_id=person.id, customer_id=customer.id, location=key, purpose="现场支撑", man_days=3),
                    models.PageSnapshot(kind="special", ref_id=special.id, label="2098-12-01", title=key, payload_json=json.dumps({"progress": "正文" * 5000}, ensure_ascii=False)),
                    models.Notification(recipient_id=person.id, kind="test", title=key + "我的通知", body=key),
                    models.Notification(recipient_id=admin.id, kind="test", title=key + "其他人的私信", body=key),
                    models.Notification(recipient_id=None, kind="test", title=key + "广播", body=key)])
        rows1 = [{"issue_id": "SDTS20980101001", "title": key + "旧问题", "severity": "严重", "group": "组A"},
                 {"issue_id": "SDTS20980101002", "title": key + "保留问题", "severity": "一般", "group": "组B"}]
        rows2 = [rows1[1], {"issue_id": "SDTS20980102001", "title": key + "新问题", "severity": "致命", "group": "组A", "estimated_close": "2000-01-01"}]
        snapshots = []
        for stamp, rows in [("2098-01-01", rows1), ("2098-01-02", rows2)]:
            name = key + stamp + ".json"
            (directory / name).write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
            snap = models.IssueSnapshot(project=key, snapshot_date=stamp, total=2, data_file=name)
            db.add(snap); db.flush(); snapshots.append(snap)
        missing = models.IssueSnapshot(project=key + "-missing", snapshot_date="2098-01-01", total=10, data_file="missing.json")
        db.add(missing); db.flush()
        db.add_all([models.IssueSnapshotStat(snapshot_id=missing.id, dimension="group", dim_key="组A", count=10, score=30),
                    models.IssueSnapshotStat(snapshot_id=missing.id, dimension="severity", dim_key="严重", count=10, score=30)])
        db.commit()
        result = {"key": key, "project": project.id, "major": major.id, "release": release.id, "build": build.id,
                  "special": special.id, "plan": plan.id, "root": root.id, "machine": machine.id, "license": license.id, "person": person.id,
                  "long_text": root.current_progress, "snapshots": [s.id for s in snapshots], "missing": missing.id,
                  "admin": {"Authorization": "Bearer " + create_access_token({"sub": admin.username})},
                  "normal": {"Authorization": "Bearer " + create_access_token({"sub": person.username})}}
    with patch("routers.config._load", return_value=cfg):
        try:
            yield result
        finally:
            with SessionLocal() as db:
                for model, previous_id in before_ids.items():
                    db.query(model).filter(model.id > previous_id).delete(synchronize_session=False)
                db.commit()


def query(client, data, **payload):
    response = client.post("/api/mcp-query/query", headers=data["admin"], json=payload)
    assert response.status_code == 200, response.text
    return response.json()


def test_catalog_covers_all_business_models_and_queries_every_source(client, data):
    import models
    from mcp_catalog import SOURCES
    names = {mapper.class_.__name__ for mapper in models.Base.registry.mappers}
    assert names - {spec.model_name for spec in SOURCES.values()} == {"SpecialEditLock"}
    catalog = client.get("/api/mcp-query/catalog", headers=data["admin"]).json()
    assert len(catalog["sources"]) == 66
    assert set(catalog["modules"]) >= {"customers", "versions", "iterations", "issues", "specials", "domains", "wbs", "people", "handbook", "history"}
    for source in catalog["sources"]:
        result = query(client, data, source=source["source"], limit=1)
        assert result["returned"] <= 1
        detail = client.get("/api/mcp-query/catalog", params={"source": source["source"]}, headers=data["admin"]).json()
        assert detail["sources"][0]["fields"]


def test_permission_isolation_and_no_credentials_or_filesystem_paths(client, data):
    assert client.get("/api/mcp-query/catalog").status_code == 401
    assert client.post("/api/mcp-query/query", json={"source": "customers"}).status_code == 401
    catalog = client.get("/api/mcp-query/catalog", headers=data["normal"]).json()
    assert "operation_logs" not in {r["source"] for r in catalog["sources"]}
    assert client.post("/api/mcp-query/query", headers=data["normal"], json={"source": "operation_logs"}).status_code == 403
    people = query(client, data, source="users", keyword=data["key"])
    assert "password_hash" not in str(people)
    files = query(client, data, source="machine_licenses", filters=[{"field": "id", "value": data["license"]}])
    assert "private/path.lic" not in str(files)
    assert files["items"][0]["download_url"].endswith("/download")
    response = client.post("/api/mcp-query/query", headers=data["normal"], json={"source": "notifications", "keyword": data["key"]})
    assert response.status_code == 200
    assert response.json()["total"] == 2
    assert "其他人的私信" not in response.text
    broadcast = next(r for r in response.json()["items"] if r["recipient_id"] is None)
    from database import SessionLocal
    import models
    with SessionLocal() as db:
        db.add(models.NotificationRead(notification_id=broadcast["id"], user_id=data["person"]))
        db.commit()
    read = client.post("/api/mcp-query/query", headers=data["normal"], json={"source": "notifications", "keyword": data["key"], "filters": [{"field": "is_read", "value": True}]}).json()
    assert read["total"] == 1 and read["items"][0]["id"] == broadcast["id"]
    assert read["items"][0]["is_read"] is True
    private = query(client, data, source="notifications", keyword=data["key"] + "其他人的私信")["items"][0]
    assert client.post("/api/mcp-query/query", headers=data["normal"], json={"action": "field", "source": "notifications", "record_id": str(private["id"]), "field": "body"}).status_code == 404


def test_wbs_complete_pagination_long_rich_text_and_whole_set_aggregation(client, data):
    filters = [{"field": "plan_id", "value": data["plan"]}]
    pages = [query(client, data, source="wbs_items", filters=filters, offset=i, limit=50) for i in (0, 50, 100)]
    assert [p["returned"] for p in pages] == [50, 50, 21]
    assert len({r["id"] for p in pages for r in p["items"]}) == 121
    assert not pages[-1]["has_more"]
    detail = query(client, data, action="detail", source="wbs_items", record_id=str(data["root"]))
    assert detail["record"]["_long_fields"][0]["field"] == "current_progress"
    chunks, offset = [], 0
    while True:
        part = query(client, data, action="field", source="wbs_items", record_id=str(data["root"]), field="current_progress", text_offset=offset, text_limit=1234)
        chunks.append(part["text"]); offset += len(part["text"])
        if not part["has_more"]:
            break
    assert "".join(chunks) == data["long_text"]
    stats = query(client, data, action="summary", source="wbs_items", filters=filters, metric="sum", metric_field="man_days")
    assert stats["matching_records"] == 121 and stats["items"][0]["value"] == 240
    grouped = query(client, data, action="summary", source="wbs_items", filters=filters, group_by=["status"])
    assert sum(g["value"] for g in grouped["items"]) == 121
    children = query(client, data, action="related", source="wbs_items", record_id=str(data["root"]), related_source="wbs_items", via="parent_id", direction="children", limit=1)
    assert children["total"] == 120
    parent = query(client, data, action="related", source="wbs_items", record_id=str(children["items"][0]["id"]), related_source="wbs_items", via="parent_id", direction="parent")
    assert parent["items"][0]["id"] == data["root"]


def test_version_tree_and_special_relationships(client, data):
    majors = query(client, data, action="related", source="roadmap_projects", record_id=str(data["project"]), related_source="major_versions")
    assert majors["items"][0]["id"] == data["major"]
    builds = query(client, data, action="related", source="release_versions", record_id=str(data["release"]), related_source="iteration_versions")
    assert builds["items"][0]["id"] == data["build"]
    content = query(client, data, action="related", source="specials", record_id=str(data["special"]), related_source="special_contents")
    assert "富文本进展" in content["items"][0]["progress_summary"]
    tasks = query(client, data, action="summary", source="special_tasks", filters=[{"field": "special_id", "value": data["special"]}], metric="sum", metric_field="workload")
    assert tasks["items"][0]["value"] == 4


def test_global_search_finds_every_major_module(client, data):
    found = query(client, data, action="search", keyword=data["key"], limit=100)
    assert found["total"] > 100
    all_hits = found["items"]
    while found["has_more"]:
        found = query(client, data, action="search", keyword=data["key"], offset=found["offset"] + found["returned"], limit=100)
        all_hits += found["items"]
    sources = {r["source"] for r in all_hits}
    assert sources >= {"customers", "customer_status", "specials", "special_contents", "special_risks", "domain_risks", "iteration_requirements", "wbs_plans", "wbs_items", "issue_records", "page_snapshots"}
    assert query(client, data, action="search", source="iteration_requirement_links", keyword="not-present-anywhere")["total"] == 0


def test_issue_raw_latest_history_di_and_read_only_flow(client, data):
    filters = [{"field": "project", "value": data["key"]}]
    latest = query(client, data, source="issue_records", filters=filters)
    assert latest["total"] == 2 and latest["complete"]
    assert {r["issue_id"] for r in latest["items"]} == {"SDTS20980101002", "SDTS20980102001"}
    history = query(client, data, source="issue_records", filters=[*filters, {"field": "snapshot_date", "value": "2098-01-01"}])
    assert {r["issue_id"] for r in history["items"]} == {"SDTS20980101001", "SDTS20980101002"}
    stats = query(client, data, action="summary", source="issue_records", filters=filters, metric="sum", metric_field="di_score")
    assert stats["items"][0]["value"] == 11
    summary = query(client, data, action="issue_analysis", project=data["key"])
    assert summary["items"][0]["di_total"] == 11 and summary["items"][0]["overdue"] == 1
    flow = query(client, data, action="issue_analysis", project=data["key"], analysis="flow")
    assert flow["items"][0]["is_baseline"] and flow["items"][0]["created"] is None
    assert flow["items"][1]["created"] == 1 and flow["items"][1]["resolved"] == 1
    from database import SessionLocal
    import models
    with SessionLocal() as db:
        assert db.query(models.IssueSnapshotFlow).filter(models.IssueSnapshotFlow.project == data["key"]).count() == 0


def test_missing_issue_file_is_not_reported_as_no_issues(client, data):
    missing = query(client, data, source="issue_records", filters=[{"field": "project", "value": data["key"] + "-missing"}])
    assert not missing["complete"] and missing["warnings"][0]["expected"] == 10
    summary = query(client, data, action="issue_analysis", project=data["key"] + "-missing")
    assert not summary["complete"]
    assert summary["items"][0]["total"] == 10
    assert summary["items"][0]["di_total"] == 30
    assert summary["items"][0]["overdue"] is None


def test_uncollected_project_is_not_reported_as_zero_issues(client, data):
    source = query(client, data, source="issue_records", filters=[{"field": "project", "value": "never-collected-" + data["key"]}])
    assert not source["complete"] and source["warnings"][0]["code"] == "NO_SNAPSHOTS"
    analysis = query(client, data, action="issue_analysis", project="never-collected-" + data["key"])
    assert not analysis["complete"] and analysis["warnings"][0]["code"] == "NO_SNAPSHOTS"


def test_issue_file_reader_cannot_escape_snapshot_directory(client, data, tmp_path):
    from types import SimpleNamespace
    from mcp_query import _snapshot_rows
    folder = tmp_path / "snapshots"
    folder.mkdir()
    (tmp_path / "outside.json").write_text('[{"private":"not an issue"}]')
    with patch("routers.config._load", return_value={"issue_snapshot_dir": str(folder)}):
        rows, complete = _snapshot_rows(SimpleNamespace(data_file="../outside.json", total=1))
    assert not rows and not complete


def test_audit_datetime_filters_use_project_local_timezone(client, data):
    from datetime import datetime, timedelta
    customer = query(client, data, source="customers", keyword=data["key"])["items"][0]
    local_start = (datetime.fromisoformat(customer["created_at"]) - timedelta(minutes=1)).replace(tzinfo=None).isoformat()
    result = query(client, data, source="customers", filters=[{"field": "id", "value": customer["id"]},
                   {"field": "created_at", "op": "gte", "value": local_start}])
    assert result["total"] == 1


def test_issue_numeric_sort_is_not_lexicographic(client, data):
    rows = [{"id": str(i), "di_score": score} for i, score in enumerate([1, 3, 10])]
    with patch("mcp_query.virtual_records", return_value=(rows, [])):
        result = query(client, data, source="issue_records", fields=["id", "di_score"], order_by="di_score", descending=True)
    assert [r["di_score"] for r in result["items"]] == [10, 3, 1]


@pytest.mark.parametrize("payload", [
    {"source": "sqlite_master"}, {"source": "users", "fields": ["password_hash"]},
    {"source": "users", "filters": [{"field": "password_hash", "value": "x"}]},
    {"source": "customers", "order_by": "id; DELETE FROM users"},
    {"source": "customers", "filters": [{"field": "id", "value": "1 OR 1=1"}]},
    {"source": "customers", "filters": [{"field": "id", "op": "in", "value": "not-a-list"}]},
    {"source": "customers", "sql": "SELECT * FROM users"}, {"source": "customers", "limit": 1000},
])
def test_arbitrary_tables_fields_sql_and_invalid_filters_rejected(client, data, payload):
    assert client.post("/api/mcp-query/query", headers=data["admin"], json=payload).status_code in (400, 422)


def test_queries_leave_database_unchanged_and_pool_connections_writable(client, data):
    from database import engine
    from routers.mcp_query import read_session
    from sqlalchemy import text
    from sqlalchemy.exc import OperationalError

    def dump():
        with engine.connect() as connection:
            return list(connection.connection.driver_connection.iterdump())
    before = dump()
    query(client, data, source="annual_iterations", keyword=data["key"])
    query(client, data, source="special_contents")
    query(client, data, action="issue_analysis", project=data["key"], analysis="flow")
    assert dump() == before
    reader = read_session()
    session = next(reader)
    with pytest.raises(OperationalError):
        session.execute(text("UPDATE customers SET code=code WHERE 0"))
    reader.close()
    with engine.connect() as connection:
        assert connection.exec_driver_sql("PRAGMA query_only").scalar() == 0
