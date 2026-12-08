"""综合汇报必须来自业务记录，保留长文本，分页、字体与数据范围可核对。"""
import io
from datetime import datetime

from pptx import Presentation
import pytest


@pytest.fixture
def report_data(client, tmp_path, monkeypatch):
    import models
    from database import SessionLocal
    from routers import issues
    import json

    monkeypatch.setattr(issues, "_snapshot_root", lambda: tmp_path)
    db = SessionLocal()
    customer = models.Customer(code="REPORT-CUSTOMER", display_name="汇报验证客户")
    group = models.ResourceGroup(code="REPORT-PL", name="验证组", kind="pl")
    project = models.RoadmapProject(name="汇报验证项目")
    special = models.Special(name="汇报验证专项", owner="专项负责人")
    db.add_all([customer, project, special, group])
    db.flush()
    major = models.MajorVersion(project_id=project.id, version_no="SPC120", line="master")
    machine = models.CustomerStatus(customer_id=customer.id, machine_id="REPORT-M1", battlefield="汇报验证客户",
        model="YLS3000", field_version="SPC121", current_stage="客户验证", customer_status="现场验证进展")
    db.add_all([major, machine])
    db.flush()
    release = models.ReleaseVersion(major_version_id=major.id, version_no="SPC121", planned_date=datetime(2026, 11, 1))
    content = models.DomainContent(group_id=group.id, recent_work="<p>领域当前主要进展</p>")
    db.add(content)
    long_text = "完整长段落" * 130 + "保留到最后的业务结论"
    db.add_all([release,
        models.SpecialContent(special_id=special.id, goal="<p>专项验证目标</p>", progress_summary="<p>专项关键进展</p>", overview_light="yellow"),
        models.SpecialTask(special_id=special.id, content="专项待办问题", progress="<p>专项事务进展</p>", owner="事务责任人"),
        models.SpecialRisk(special_id=special.id, content="专项关键风险", progress="专项应对措施", owner="风险责任人"),
        models.DomainRisk(content="领域风险", progress="<p>领域风险措施</p>", risk_level="高"),
        models.CustomerIssue(machine_status_id=machine.id, customer_id=customer.id, kind="issue",
            description=long_text, owner_name="客户问题责任人", progress_note="客户问题处理进展", status="待升级版本"),
        models.CustomerIssue(machine_status_id=machine.id, customer_id=customer.id, kind="issue",
            description="已闭环验证问题", status="CLOSED"),
    ])
    project_name = "REPORT-ISSUES"
    for day in ("2026-11-01", "2026-11-08", "2026-11-15"):
        raw = [{"issue_id": "REPORT-001", "title": "问题单验证描述", "severity": "严重", "owner": "问题单责任人", "group": "验证组", "status": "定位中", "estimated_close": "2999-11-20"},
               {"issue_id": "REPORT-002", "title": "提示类验证描述", "severity": "提示", "status": "待处理"}]
        filename = day + ".json"
        (tmp_path / filename).write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
        snap = models.IssueSnapshot(project=project_name, snapshot_date=day, total=2, data_file=filename)
        db.add(snap)
        db.flush()
        db.add(models.IssueSnapshotStat(snapshot_id=snap.id, dimension="severity", dim_key="严重", count=1, score=3))
        db.add(models.IssueSnapshotStat(snapshot_id=snap.id, dimension="severity", dim_key="提示", count=1, score=0.1))
    db.add(models.IssueTrack(project=project_name, issue_id="REPORT-001", progress="真实问题跟踪进展", plan_version="SPC121", merge_status="未合入"))
    db.commit()
    payload = {"title": "开发环境验证数据 · 综合汇报", "presenter": "汇报验证人",
        "version_project_ids": [project.id], "customer_ids": [customer.id], "special_ids": [special.id], "issue_projects": [project_name]}
    yield payload
    db.query(models.IssueSnapshotStat).filter(models.IssueSnapshotStat.snapshot_id.in_(
        db.query(models.IssueSnapshot.id).filter_by(project=project_name))).delete(synchronize_session=False)
    db.query(models.IssueSnapshot).filter_by(project=project_name).delete()
    db.query(models.IssueTrack).filter_by(project=project_name).delete()
    db.query(models.DomainRisk).filter_by(content="领域风险").delete()
    db.delete(content)
    db.delete(group)
    for obj in (special, machine, customer, major, project):
        db.delete(obj)
    db.commit()
    db.close()


def test_report_matches_saved_pages(client, admin_headers, report_data):
    result = client.post("/api/reports/preview", headers=admin_headers, json=report_data)
    assert result.status_code == 200, result.text
    sections = {s["key"]: s for s in result.json()["sections"]}
    assert len(sections) == 5
    assert sections["versions"]["timeline"][0]["version"] == "SPC121"
    assert sections["customers"]["count"] == 1
    assert "已闭环验证问题" not in str(sections["customers"])
    assert "待升级版本" in str(sections["customers"])
    assert sections["issues"]["panels"][0]["di"] == [3.1, 3.1, 3.1]
    assert "真实问题跟踪进展" in str(sections["issues"])
    assert "专项应对措施" in str(sections["specials"])
    assert "domains" in sections and "risks" not in sections
    assert "领域当前主要进展" in str(sections["domains"])
    assert "当前关键问题" in sections["customers"]["tables"][0]["headers"]
    assert result.json()["sections"][-1]["key"] == "domains"
    assert "<p>" not in str(sections)


def test_report_pptx_full_text_layout_font(client, admin_headers, report_data, tmp_path):
    response = client.post("/api/reports/export.pptx", headers=admin_headers, json=report_data)
    assert response.status_code == 200, response.text
    deck = Presentation(io.BytesIO(response.content))
    text = []
    pages = []
    zero_is_visible = False
    for slide in deck.slides:
        for shape in slide.shapes:
            assert shape.left >= -1000 and shape.top >= -1000
            assert shape.left + shape.width <= deck.slide_width + 1000
            assert shape.top + shape.height <= deck.slide_height + 1000
            if shape.has_table:
                assert shape.top + sum(row.height for row in shape.table.rows) <= 6.67 * 914400
                text.extend(cell.text for row in shape.table.rows for cell in row.cells)
                for row in shape.table.rows:
                    if row.cells[0].text == "超预计闭环日期":
                        zero_is_visible = row.cells[1].text == "0"
                    for cell in row.cells:
                        for paragraph in cell.text_frame.paragraphs:
                            for run in paragraph.runs:
                                assert run.font.name == "微软雅黑"
            if shape.has_text_frame:
                text.append(shape.text)
                if shape.name == "pptx-page-number":
                    pages.append(shape.text)
    combined = "".join(text)
    assert "保留到最后的业务结论" in combined.replace("\n", "")
    assert "专项待办问题" in combined and "客户问题处理进展" in combined
    assert pages == [f"{index} / {len(deck.slides)}" for index in range(1, len(deck.slides) + 1)]
    assert any(shape.has_chart for slide in deck.slides for shape in slide.shapes)
    assert zero_is_visible, "计数为 0 时必须显示 0"
    (tmp_path / "report.pptx").write_bytes(response.content)


def test_report_filters_dates_closed_and_chapters(client, admin_headers, report_data):
    payload = dict(report_data, sections=["issues", "customers"], issue_date="2026-11-08", include_closed=True)
    r = client.post("/api/reports/preview", headers=admin_headers, json=payload)
    assert r.status_code == 200, r.text
    data = r.json()
    assert [s["key"] for s in data["sections"]] == ["issues", "customers"]
    assert data["sections"][0]["panels"][0]["dates"] == ["2026-11-01", "2026-11-08"]
    assert "已闭环验证问题" in str(data)


def test_report_missing_snapshot_is_not_zero(client, admin_headers, report_data, monkeypatch, tmp_path):
    from routers import issues
    monkeypatch.setattr(issues, "_snapshot_root", lambda: tmp_path / "missing")
    r = client.post("/api/reports/export.pptx", headers=admin_headers, json=report_data)
    assert r.status_code == 409
    assert "不完整" in r.json()["detail"]


def test_report_scope_and_auth_validation(client, admin_headers):
    assert client.get("/api/reports/options").status_code == 401
    assert client.post("/api/reports/export.pptx", headers=admin_headers, json={"sections": []}).status_code == 422
    assert client.post("/api/reports/preview", headers=admin_headers, json={"sections": ["issues"]}).status_code == 422
    assert client.post("/api/reports/preview", headers=admin_headers, json={"sections": ["versions"], "version_project_ids": [987654321]}).status_code == 422


def test_latest_two_majors_builds_and_requirement_scope(client, admin_headers, report_data):
    import models
    from database import SessionLocal
    with SessionLocal() as db:
        major = db.query(models.MajorVersion).filter_by(project_id=report_data["version_project_ids"][0]).one()
        major.range_start = datetime(2026, 12, 1)
        other = models.MajorVersion(project_id=major.project_id, version_no="SECOND", range_start=datetime(2026, 11, 1))
        old = models.MajorVersion(project_id=major.project_id, version_no="OLD-EXCLUDED", range_start=datetime(2020, 1, 1))
        db.add_all([other, old])
        release = major.release_versions[0]
        build = models.IterationVersion(major_version_id=major.id, release_version_id=release.id, version_no="SPC121B001")
        db.add(build); db.flush()
        iteration = db.query(models.AnnualIteration).first()
        req = models.IterationRequirement(iteration_id=iteration.id, req_no="SR-EXPORT", ar_no="AR-EXPORT",
            title="B版本交付范围", target_version_id=build.id)
        db.add(req); db.commit()
        try:
            r = client.post("/api/reports/preview", headers=admin_headers, json=dict(report_data, sections=["versions"]))
            assert r.status_code == 200, r.text
            section = r.json()["sections"][0]
            assert section["count"] == 2
            assert "OLD-EXCLUDED" not in str(section)
            assert any(row["version"] == "SPC121B001" for row in section["timeline"])
            assert "B版本交付范围" in str(section["tables"])
            assert "AR-EXPORT" in str(section["tables"])
        finally:
            db.delete(req); db.delete(build); db.delete(other); db.delete(old); db.commit()


def test_page_exports_follow_page_filters(client, admin_headers, report_data):
    for path, params in [
        ("/api/reports/issues.pptx", {"project": report_data["issue_projects"][0], "date": "2026-11-08"}),
        ("/api/reports/domain-risks.pptx", {"include_done": False}),
        ("/api/reports/domains.pptx", {})]:
        r = client.get(path, params=params, headers=admin_headers)
        assert r.status_code == 200, r.text
        deck = Presentation(io.BytesIO(r.content))
        text = " ".join(cell.text for slide in deck.slides for shape in slide.shapes if shape.has_table
                        for row in shape.table.rows for cell in row.cells)
        if "issues" in path:
            assert "验证组" in text and "2026-11-15" not in text
        if "risks" in path:
            assert "领域风险措施" in text and "专项关键风险" not in text


def test_page_images_keep_whole_graph(client, admin_headers):
    import base64
    from PIL import Image
    image = io.BytesIO()
    Image.new("RGB", (1600, 900), "white").save(image, format="PNG")
    data = image.getvalue()
    payload = {"title": "网页原图", "slides": [{"title": "完整主干与分支图",
        "png": "data:image/png;base64," + base64.b64encode(data).decode(),
        "notes": "SPC121：SR-001 | AR-001 | 现场稳定性改进"}]}
    response = client.post("/api/reports/pages.pptx", json=payload, headers=admin_headers)
    assert response.status_code == 200, response.text
    deck = Presentation(io.BytesIO(response.content))
    assert len(deck.slides) == 1
    pictures = [shape for shape in deck.slides[0].shapes if shape.shape_type == 13]
    assert len(pictures) == 1 and pictures[0].image.blob == data
    assert deck.slides[0].notes_slide.notes_text_frame.text == payload["slides"][0]["notes"]
    payload["slides"][0]["png"] = "data:image/png;base64,not-valid"
    assert client.post("/api/reports/pages.pptx", json=payload, headers=admin_headers).status_code == 422
