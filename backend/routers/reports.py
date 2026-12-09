"""从业务页面的相同数据源生成综合汇报。"""
from datetime import date, datetime
from typing import Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy.orm import Session

import enums
import models
from auth import get_current_user, require_admin
from database import get_db
from op_log import log_op
from routers import domains, issues, specials, major_versions
from routers.config import _load
from routers._issue_source import is_overdue, overdue_stats
from timeutil import CN_TZ
from page_pptx import NativeDeck, build_native_deck

router = APIRouter(prefix="/api/reports", tags=["reports"])


@router.post("/editable.pptx")
def export_editable_pages(payload: NativeDeck, request: Request, db: Session = Depends(get_db), user=Depends(get_current_user)):
    if len(payload.model_dump_json()) > 12000000:
        raise HTTPException(413, "导出内容过大，请缩小业务范围")
    try:
        output = build_native_deck(payload)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    log_op(db, action="导出PPT", target="原生表格与图表", detail=f"pages={len(payload.slides)}", user=user, request=request)
    return StreamingResponse(output, media_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
        headers={"Content-Disposition": "attachment; filename=editable-page-report.pptx"})

Section = Literal["versions", "issues", "customers", "specials", "risks", "domains"]
TITLES = {"versions": "版本计划", "issues": "问题单状态与趋势", "customers": "客户面版本与关键问题",
          "specials": "专项进展与问题", "risks": "风险跟踪", "domains": "领域进展"}
STATUS_LABELS = {"OPEN": "进行中", "CLOSED": "已闭环", "open": "进行中", "closed": "已闭环"}


class ReportOptions(BaseModel):
    title: str = Field(default="项目进展汇报", min_length=1, max_length=60)
    presenter: str = Field(default="", max_length=40)
    sections: list[Section] = Field(default_factory=lambda: [key for key in TITLES if key != "risks"], min_length=1, max_length=6)
    version_project_ids: list[int] = Field(default_factory=list, max_length=200)
    customer_ids: list[int] = Field(default_factory=list, max_length=500)
    special_ids: list[int] = Field(default_factory=list, max_length=500)
    issue_projects: list[str] = Field(default_factory=list, max_length=100)
    issue_date: date | None = None
    include_closed: bool = False
    include_inactive: bool = False
    include_issue_details: bool = False
    domain_year: int | None = None
    domain_month: int | None = Field(default=None, ge=1, le=12)
    domain_release_version_id: int | None = None
    domain_issue_project: str | None = None
    domain_include_hidden: bool = False

    @field_validator("title")
    @classmethod
    def clean_title(cls, value):
        if not value.strip():
            raise ValueError("请填写汇报标题")
        return value.strip()

    @model_validator(mode="after")
    def validate_scope(self):
        if len(set(self.sections)) != len(self.sections):
            raise ValueError("章节不能重复")
        if "issues" in self.sections and not self.issue_projects:
            raise ValueError("请选择问题单采集项目")
        return self


def _text(value):
    return specials._strip_html(str(value or ""))


def _day(value):
    return value.strftime("%Y-%m-%d") if isinstance(value, (datetime, date)) else str(value or "")[:10]


def _table(title, headers, rows, ratios, note="", long_cols=()):
    return {"title": title, "headers": headers, "rows": rows, "ratios": ratios,
            "note": note, "long_cols": list(long_cols)}


def _selected(query, column, ids):
    return query.filter(column.in_(ids)) if ids else query


def _scope_ids(db, model, ids, label):
    if ids and db.query(model).filter(model.id.in_(set(ids))).count() != len(set(ids)):
        raise HTTPException(422, f"{label}选择已失效，请刷新后重选")


@router.get("/options")
def options(db: Session = Depends(get_db), user=Depends(require_admin)):
    cfg = _load()
    projects = db.query(models.RoadmapProject).order_by(models.RoadmapProject.id).all()
    customers = db.query(models.Customer).order_by(models.Customer.sort_order, models.Customer.id).all()
    special_rows = db.query(models.Special).order_by(models.Special.sort_order, models.Special.id).all()
    issue_projects = {r[0] for r in db.query(models.IssueSnapshot.project).distinct()}
    issue_projects.update(cfg.get("issue_api_projects") or [])
    return {"version_projects": [{"id": p.id, "name": p.name} for p in projects],
            "customers": [{"id": c.id, "name": c.display_name or c.code} for c in customers],
            "specials": [{"id": s.id, "name": s.name, "active": s.is_active} for s in special_rows],
            "issue_projects": sorted(issue_projects)}


def collect_report(opts: ReportOptions, db: Session, user):
    """只读取已保存的业务数据；生成过程中不触发采集或迁移。"""
    sections = []
    now = datetime.now(CN_TZ)
    if "versions" in opts.sections:
        _scope_ids(db, models.RoadmapProject, opts.version_project_ids, "版本项目")
        q = _selected(db.query(models.MajorVersion), models.MajorVersion.project_id, opts.version_project_ids)
        candidates = q.order_by(models.MajorVersion.range_start.desc(), models.MajorVersion.created_at.desc(), models.MajorVersion.id.desc()).all()
        majors, per_project = [], {}
        for major in candidates:
            if per_project.get(major.project_id, 0) < 2:
                majors.append(major)
                per_project[major.project_id] = per_project.get(major.project_id, 0) + 1
        timeline, contents = [], []
        for major in majors:
            if not major.release_versions:
                timeline.append({"project": major.project.name if major.project else "未关联项目",
                    "major": major.version_no, "major_id": major.id, "line": "主干" if major.line == "master" else major.branch_name or "分支",
                    "version": "尚无发布版本", "tier": "release", "parent": "",
                    "planned": _day(major.range_start), "actual": ""})
            for release in major.release_versions:
                nodes = [(release, "release", "")]
                nodes.extend((build, "iteration", release.version_no) for build in release.iteration_versions)
                for version, tier, parent in nodes:
                    timeline.append({"project": major.project.name if major.project else "未关联项目",
                        "major": major.version_no, "major_id": major.id, "line": "主干" if major.line == "master" else major.branch_name or "分支",
                        "version": version.version_no, "tier": tier, "parent": parent,
                        "planned": _day(version.planned_date), "actual": _day(version.actual_release_date)})
                    scope = major_versions.timeline_requirements(version_id=version.id, tier=tier, db=db)
                    for kind, label in (("products", "产品需求"), ("domains", "领域需求")):
                        for requirement in scope[kind]:
                            contents.append([version.version_no, label,
                                requirement.get("req_no", ""), requirement.get("ar_no", ""),
                                requirement["title"], requirement["owner"]])
        sections.append({"key": "versions", "title": TITLES["versions"], "count": len(majors),
            "timeline": timeline, "tables": [_table("各版本合入需求范围",
                ["版本 / B版本", "类型", "SR", "AR", "需求内容", "责任人"], contents,
                [1.6, 1, 1.3, 1.3, 4, 1.2],
                "来源：版本管理节点悬停的交付需求范围；已变更需求剔除。计划交付范围不等同于已完成合入。")]})
    if "customers" in opts.sections:
        _scope_ids(db, models.Customer, opts.customer_ids, "客户")
        q = _selected(db.query(models.CustomerStatus), models.CustomerStatus.customer_id, opts.customer_ids)
        machines = q.order_by(models.CustomerStatus.customer_id, models.CustomerStatus.id).all()
        status_rows, problem_rows = [], []
        rank = enums.CUSTOMER_ISSUE_STATUS_RANK
        for machine in machines:
            customer = machine.battlefield or "未填写客户"
            status_rows.append([customer, machine.machine_id, machine.model, machine.field_version,
                                machine.current_stage, "\n".join(_text(i.description) for i in sorted(machine.issues,
                                    key=lambda item: (rank.get(item.status, 9), item.sort_order or 0, item.id))
                                    if i.kind in ("issue", "demand") and (opts.include_closed or i.status != "CLOSED"))])
            for issue in sorted(machine.issues, key=lambda i: (rank.get(i.status, 9), i.sort_order or 0, i.id)):
                if issue.kind == "task" or (not opts.include_closed and issue.status == "CLOSED"):
                    continue
                problem_rows.append([f"{customer}\n{machine.machine_id}",
                    f"{issue.urgency or ''}\n{issue.issue_ref or ''}\n{_text(issue.description)}",
                    issue.owner_name or "未填写", STATUS_LABELS.get(issue.status, issue.status),
                    _text(issue.progress_note), f"{issue.merge_version_label or '未填写合入版本'}\n计划解决 {_day(issue.due_date) or '未填写'}"])
        sections.append({"key": "customers", "title": TITLES["customers"], "count": len(machines), "tables": [
            _table("客户面版本与现场进展", ["客户", "机台", "型号", "现场版本", "当前阶段", "当前关键问题"], status_rows, [1.4, 1.1, 1.1, 1.5, 1.5, 4], "来源：客户面管理；现场版本回源机台。", (0, 1, 2, 3, 4, 5)),
            _table("客户关键问题与需求", ["客户 / 机台", "问题与重要程度", "责任人", "状态", "当前进展", "合入版本 / 计划解决"], problem_rows, [1.4, 3, 1, 1.1, 3, 2],
                "包含问题与需求；待升级版本、挂起均保留为未闭环事项。", (0, 1, 4, 5))]})
    if "specials" in opts.sections or "risks" in opts.sections:
        _scope_ids(db, models.Special, opts.special_ids, "专项")
        q = _selected(db.query(models.Special), models.Special.id, opts.special_ids)
        if not opts.include_inactive:
            q = q.filter(models.Special.is_active.is_(True))
        special_rows = q.order_by(models.Special.sort_order, models.Special.id).all()
    if "specials" in opts.sections:
        overview, tasks = [], []
        for index, special in enumerate(special_rows, 1):
            row = specials._overview_row(index, special, now.date())
            overview.append([row.name, row.goal, row.progress, "\n".join(f"{r.content}｜措施：{r.progress}｜责任人：{r.owner}" for r in row.risks) or "暂无未闭环风险", enums.SPECIAL_OVERVIEW_LIGHT_LABELS.get(row.light, row.light), row.owner])
            for task in special.tasks:
                if not opts.include_closed and task.status == "closed":
                    continue
                tasks.append([special.name, _text(task.content), _text(task.progress), task.owner,
                              task.planned_close_date, "已闭环" if task.status == "closed" else "进行中"])
        sections.append({"key": "specials", "title": TITLES["specials"], "count": len(special_rows), "tables": [
            _table("专项进展总览", ["专项", "目标", "关键进展", "关键风险与措施", "风险灯", "责任人"], overview, [1.5, 2.2, 2.6, 3.2, 0.8, 1],
                   "来源：专项总览；风险灯采用页面相同的手工覆盖与自动判断结果。", (0, 1, 2)),
            _table("专项事务与问题处理", ["专项", "事务 / 问题", "当前进展", "责任人", "计划闭环", "状态"], tasks, [1.4, 3.3, 3.3, 1, 1.3, 1], long_cols=(0, 1, 2))]})
    if "risks" in opts.sections:
        users = {u.id: u.full_name or u.username for u in db.query(models.User).all()}
        groups = {g.id: g.name for g in db.query(models.ResourceGroup).all()}
        domains = db.query(models.DomainRisk).order_by(models.DomainRisk.sort_order, models.DomainRisk.id).all()
        risk_rows = []
        for risk in domains:
            if not opts.include_closed and risk.status == "CLOSED":
                continue
            risk_rows.append([f"领域 / {groups.get(risk.domain_id, '未填写领域')}",
                risk.risk_level or "事务", _text(risk.content), _text(risk.progress),
                users.get(risk.owner_id, "未填写"), f"{STATUS_LABELS.get(risk.status, risk.status)}\n{_day(risk.planned_close_date) or '未填计划日期'}"])
        for special in special_rows:
            for risk in special.risks:
                if not opts.include_closed and risk.status == "closed":
                    continue
                risk_rows.append([f"专项 / {special.name}", "专项风险", _text(risk.content), _text(risk.progress), risk.owner,
                                  f"{'已闭环' if risk.status == 'closed' else '进行中'}\n{risk.planned_close_date or '未填计划日期'}"])
        sections.append({"key": "risks", "title": TITLES["risks"], "count": len(risk_rows), "tables": [
            _table("领域及专项风险跟踪", ["来源", "等级 / 类型", "风险描述", "应对措施与进展", "责任人", "状态 / 计划闭环"], risk_rows,
                   [1.6, 1.1, 3, 3.2, 1, 1.5], "领域风险覆盖全部领域；专项风险遵循所选专项范围。", (0, 2, 3))]})
    if "issues" in opts.sections:
        sections.append(_issues_section(opts, db, user))
    if "domains" in opts.sections:
        section = _domain_section(opts, db)
        sections.append(section)
    order = {key: index for index, key in enumerate(opts.sections)}
    sections.sort(key=lambda section: (section["key"] == "domains", order[section["key"]]))
    return {"title": opts.title.strip(), "presenter": opts.presenter.strip(), "generated_at": now.strftime("%Y-%m-%d %H:%M:%S"),
            "sections": sections, "include_closed": opts.include_closed}


def _issues_section(opts, db, user):
    panels, tables = [], []
    for project in dict.fromkeys(opts.issue_projects):
        q = db.query(models.IssueSnapshot).filter(models.IssueSnapshot.project == project)
        if opts.issue_date:
            q = q.filter(models.IssueSnapshot.snapshot_date <= opts.issue_date.isoformat())
        snapshot = q.order_by(models.IssueSnapshot.snapshot_date.desc()).first()
        if not snapshot:
            raise HTTPException(422, f"采集项目 {project} 在所选截止日之前没有快照")
        detail = issues.snapshot_detail(project=project, date=snapshot.snapshot_date, db=db, _=user)
        if detail["count"] != snapshot.total:
            raise HTTPException(409, f"{project} / {snapshot.snapshot_date} 快照明细缺失或不完整，请恢复明细文件后导出")
        raw = detail["raw"]
        overdue, unknown = overdue_stats(raw)
        tracks = {t.issue_id: t for t in db.query(models.IssueTrack).filter(models.IssueTrack.project == project)}
        counts = {}
        for row in raw:
            state = row.get("status") or "未标注"
            counts[state] = counts.get(state, 0) + 1
        summary = [["未闭环库存", len(raw)], ["DI 加权分", detail["di_total"]],
                   ["超预计闭环日期", overdue], ["预计闭环日期缺失", unknown]]
        summary.extend([f"源系统状态 / {key}", count] for key, count in sorted(counts.items()))
        note = f"来源：{project} · 采集日 {snapshot.snapshot_date}；快照只包含未关闭、未撤销的问题单。"
        tables.append(_table(f"{project} · 问题单状态", ["指标 / 源系统状态", "数量 / 分值"], summary, [7, 3], note))
        selected = raw if opts.include_issue_details else [r for r in raw if r.get("severity") in ("致命", "严重") or is_overdue(r) or r.get("issue_id") in tracks]
        rows = []
        for row in selected:
            track = tracks.get(row.get("issue_id"))
            rows.append([f"{row.get('issue_id', '')}\n{row.get('severity', '')}", _text(row.get("title")),
                f"{row.get('owner', '')}\n{row.get('group', '')}", row.get("status") or "未标注",
                _text(track.progress) if track else "未填写进展",
                f"{track.merge_status or '未填写'}\n{track.plan_version or '未填计划版本'}" if track else "未填写合入计划"])
        tables.append(_table(f"{project} · 问题处理进展", ["问题编号 / 级别", "问题描述", "责任人 / 小组", "源状态", "处理进展", "合入状态 / 版本"], rows,
            [1.7, 3.3, 1.4, 1.2, 3.2, 1.8], "包含全部问题单。" if opts.include_issue_details else "关注项包括致命、严重、超期及已填写跟踪信息的问题单。", (0, 1, 2, 4, 5)))
        group_rows = []
        for group in sorted({r.get("group") or "未归组" for r in raw}):
            members = [r for r in raw if (r.get("group") or "未归组") == group]
            group_rows.append([group, len(members), *[sum(r.get("severity") == level for r in members)
                for level in ("致命", "严重", "一般", "提示")], issues.weighted_score(members)])
        tables.append(_table(f"{project} · 各组问题单情况",
            ["小组", "未闭环", "致命", "严重", "一般", "提示", "DI"], group_rows, [2.5, 1, 1, 1, 1, 1, 1.2],
            f"与问题单管理相同快照 {snapshot.snapshot_date}；未归组保留。"))
        trend = issues.snapshot_trend(project=project, dimension="severity", db=db, _=user)
        indexes = [i for i, d in enumerate(trend["dates"]) if d <= snapshot.snapshot_date][-12:]
        panels.append({"project": project, "date": snapshot.snapshot_date,
                       "severity": detail["by_severity"], "count": len(raw),
                       "dates": [trend["dates"][i] for i in indexes], "total": [trend["total"][i] for i in indexes],
                       "di": [trend["total_di"][i] for i in indexes]})
    return {"key": "issues", "title": TITLES["issues"], "count": sum(p["count"] for p in panels), "panels": panels, "tables": tables}


@router.post("/preview")
def preview(payload: ReportOptions, db: Session = Depends(get_db), user=Depends(require_admin)):
    return collect_report(payload, db, user)


@router.post("/export.pptx")
def export(payload: ReportOptions, request: Request, db: Session = Depends(get_db), user=Depends(require_admin)):
    from report_pptx import build_report
    data = collect_report(payload, db, user)
    stream = build_report(data)
    name = f"{payload.title}-{datetime.now(CN_TZ):%Y%m%d-%H%M%S}.pptx"
    log_op(db, action="导出PPT", target="综合汇报", detail=",".join(payload.sections), user=user, request=request)
    return StreamingResponse(stream, media_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
        headers={"Content-Disposition": f"attachment; filename=project-report.pptx; filename*=UTF-8''{quote(name)}"})


def _domain_section(opts, db):
    data = domains.list_domains(year=opts.domain_year, month=opts.domain_month,
        release_version_id=opts.domain_release_version_id, include_hidden=opts.domain_include_hidden,
        project=opts.domain_issue_project, db=db)
    rows = [[r.name, r.leader_name or "未填写", _text(r.recent_work),
             f"{r.req_summary.total} / {r.req_summary.done} / {r.req_summary.delayed}",
             "\n".join(f"{risk.type}：{risk.content} {risk.status}" for risk in r.risks)] for r in data.rows]
    return {"key": "domains", "title": TITLES["domains"], "count": len(rows), "tables": [
        _table("领域进展", ["领域", "负责人", "最近主要工作", "需求 总数/完成/延期", "风险与求助"],
               rows, [1.5, 1.1, 4, 2, 3], f"来源：领域管理；需求范围 {data.iteration_label}。")]}


def _download_report(data):
    from report_pptx import build_report
    data["cover"] = False
    return StreamingResponse(build_report(data),
        media_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
        headers={"Content-Disposition": "attachment; filename=page-report.pptx"})


@router.get("/issues.pptx")
def export_issue_page(project: str, date: date | None = None,
                      db: Session = Depends(get_db), user=Depends(get_current_user)):
    opts = ReportOptions(title=f"{project}问题单汇报"[:60], sections=["issues"], issue_projects=[project], issue_date=date)
    return _download_report(collect_report(opts, db, user))


@router.get("/domain-risks.pptx")
def export_domain_risks(include_done: bool = True, db: Session = Depends(get_db), user=Depends(get_current_user)):
    risks = domains.list_domain_risks(include_done=include_done, db=db)
    rows = [[r.domain_name or "未填写领域", r.risk_level or "事务", _text(r.content), _text(r.progress),
             r.owner_name or "未填写", STATUS_LABELS.get(r.status, r.status), _day(r.planned_close_date)] for r in risks]
    section = {"key": "risks", "title": "领域风险", "count": len(rows), "tables": [
        _table("领域事务与风险跟踪", ["领域", "风险等级", "风险/事务", "当前进展", "责任人", "状态", "计划闭环"],
               rows, [1.4, 1, 3, 3, 1, 1, 1.4], "按领域管理当前的显示已闭环/挂起选项导出。")]}
    return _download_report({"title": "领域风险", "presenter": "", "generated_at": datetime.now(CN_TZ).strftime("%Y-%m-%d %H:%M:%S"),
                             "sections": [section]})


@router.get("/domains.pptx")
def export_domain_page(year: int | None = None, month: int | None = None, release_version_id: int | None = None,
                       project: str | None = None, include_hidden: bool = False,
                       db: Session = Depends(get_db), user=Depends(get_current_user)):
    opts = ReportOptions(title="领域进展", sections=["domains"], domain_year=year, domain_month=month,
        domain_release_version_id=release_version_id, domain_issue_project=project, domain_include_hidden=include_hidden)
    return _download_report(collect_report(opts, db, user))


class PageImage(BaseModel):
    title: str = Field(max_length=120)
    png: str = Field(max_length=16000000)
    notes: str = Field(default="", max_length=200000)


class PageDeck(BaseModel):
    title: str = Field(min_length=1, max_length=80)
    slides: list[PageImage] = Field(min_length=1, max_length=150)


@router.post("/pages.pptx")
def export_page_images(payload: PageDeck, request: Request, db: Session = Depends(get_db), user=Depends(get_current_user)):
    """将浏览器实际页面图表装入 PPT，保持原图完整比例。"""
    import base64
    import binascii
    import io
    from PIL import Image
    from pptx.util import Inches
    import pptx_utils as pu
    if sum(len(s.png) for s in payload.slides) > 64000000:
        raise HTTPException(413, "导出图表总量过大，请缩小业务范围")
    pres = pu._new_pres()
    for index, page in enumerate(payload.slides, 1):
        if not page.png.startswith("data:image/png;base64,"):
            raise HTTPException(422, "页面图表需要 PNG 格式")
        try:
            raw = base64.b64decode(page.png.split(",", 1)[1], validate=True)
            with Image.open(io.BytesIO(raw)) as picture:
                width, height = picture.size
                if picture.format != "PNG" or width * height > 25000000:
                    raise ValueError("图表尺寸超过限制")
                picture.verify()
        except (ValueError, OSError, binascii.Error, Image.DecompressionBombError) as exc:
            raise HTTPException(422, "页面图片无效或尺寸过大") from exc
        slide = pres.slides.add_slide(pres.slide_layouts[6])
        pu._add_header(slide, page.title, "")
        scale = min(12.5 / width, 5.95 / height)
        w, h = width * scale, height * scale
        slide.shapes.add_picture(io.BytesIO(raw), Inches((13.333 - w) / 2), Inches(1.0 + (5.95 - h) / 2), width=Inches(w), height=Inches(h))
        pu._add_footer(slide, index, len(payload.slides))
        if page.notes:
            slide.notes_slide.notes_text_frame.text = page.notes
    output = io.BytesIO()
    pres.save(output)
    output.seek(0)
    log_op(db, action="导出PPT", target="网页图表", detail=f"pages={len(payload.slides)}", user=user, request=request)
    return StreamingResponse(output, media_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
        headers={"Content-Disposition": "attachment; filename=web-page-report.pptx"})
