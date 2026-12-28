"""Bounded business queries over reviewed fields. No SQL/file-path input or writes."""
from collections import defaultdict
from datetime import date, datetime
import json
import math
from pathlib import Path
from typing import Any, Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import Boolean, Date, DateTime, Float, Integer, JSON, String, Text, case, cast, func, or_, select

import models
from mcp_catalog import MODULES, SOURCES
from timeutil import iso_local, local_to_utc


API_VERSION = 1
AUDIT_DATES = {"created_at", "updated_at", "uploaded_at", "ingested_at", "computed_at", "started_at", "finished_at", "read_at"}
RAW_ISSUE_FIELDS = "version issue_id title owner group progress severity severity_di root_cause solution progress_record estimated_close priority is_sdts year month date year_month category customer department feature subsystem module dept_path".split()
ISSUE_FIELDS = ["id", "project", "snapshot_id", "snapshot_date", *RAW_ISSUE_FIELDS,
                "di_score", "overdue", "track_owner_group", "track_progress", "merge_status", "plan_version", "plan_version_id", "merged_build", "merged_build_id"]
PUBLIC_SETTINGS = "project_name project_description about_content current_stages customer_machine_models license_throughput_packages license_algorithms license_optional_features hero_badges product_features hw_issue_sources hw_machine_cell_options hw_machine_cell_colors issue_api_projects issue_stat_departments issue_groups issue_exclude_statuses".split()
VIRTUAL = {
    "issue_records": {"module": "issues", "label": "问题单完整明细（各项目最新快照，可按 snapshot_date 查询历史）", "fields": ISSUE_FIELDS},
    "project_settings": {"module": "settings", "label": "项目名称与业务字段配置", "fields": ["id", "value"]},
}


class Filter(BaseModel):
    model_config = ConfigDict(extra="forbid")
    field: str = Field(min_length=1, max_length=64)
    op: Literal["eq", "ne", "contains", "not_contains", "in", "gt", "gte", "lt", "lte", "is_null"] = "eq"
    value: Any = None

    @field_validator("value")
    @classmethod
    def bounded_scalar(cls, value):
        values = value if isinstance(value, list) else [value]
        if len(values) > 100 or any(not isinstance(v, (str, int, float, bool, type(None))) for v in values):
            raise ValueError("筛选值必须是标量或最多100个标量的数组")
        if any((isinstance(v, str) and len(v) > 4000) or (isinstance(v, float) and not math.isfinite(v)) for v in values):
            raise ValueError("筛选值超出允许范围")
        return value


class Query(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["list", "detail", "field", "search", "related", "summary", "issue_analysis"] = "list"
    source: str = Field(default="", max_length=64, pattern=r"^[a-z_]*$")
    module: str = Field(default="", max_length=64)
    keyword: str = Field(default="", max_length=200)
    record_id: str = Field(default="", max_length=200)
    field: str = Field(default="", max_length=64)
    related_source: str = Field(default="", max_length=64)
    via: str = Field(default="", max_length=64)
    direction: Literal["", "parent", "children"] = ""
    filters: list[Filter] = Field(default_factory=list, max_length=20)
    fields: list[str] = Field(default_factory=list, max_length=50)
    group_by: list[str] = Field(default_factory=list, max_length=3)
    metric: Literal["count", "sum", "avg", "min", "max"] = "count"
    metric_field: str = Field(default="", max_length=64)
    order_by: str = Field(default="", max_length=64)
    descending: bool = False
    offset: int = Field(default=0, ge=0, le=10000000)
    limit: int = Field(default=20, ge=1, le=100)
    text_offset: int = Field(default=0, ge=0, le=100000000)
    text_limit: int = Field(default=6000, ge=1, le=20000)
    project: str = Field(default="", max_length=128)
    analysis: Literal["summary", "trend", "flow"] = "summary"
    dimension: Literal["group", "severity", "customer"] = "group"


def fail(code, message, status=400):
    raise HTTPException(status, {"code": code, "message": message})


def visible(source, user):
    if source in VIRTUAL:
        return
    spec = SOURCES.get(source)
    if not spec:
        fail("INVALID_SOURCE", "未知数据源，请先查询 get_query_catalog。")
    if spec.admin and user.role != "admin":
        fail("FORBIDDEN", "此数据源仅管理员可查询。", 403)


def fields_for(source):
    return list(VIRTUAL[source]["fields"]) if source in VIRTUAL else list(SOURCES[source].fields)


def validate_fields(source, fields):
    if any(f not in fields_for(source) for f in fields):
        fail("INVALID_FIELD", "查询包含未开放的字段，请先查看数据源目录。")


def all_sources(user, module=""):
    if module and module not in MODULES:
        fail("INVALID_MODULE", "未知业务模块，请先查看目录。")
    result = [key for key, spec in SOURCES.items() if (not spec.admin or user.role == "admin") and (not module or spec.module == module)]
    result += [key for key, spec in VIRTUAL.items() if not module or spec["module"] == module]
    return sorted(result)


def module_for(source):
    return VIRTUAL[source]["module"] if source in VIRTUAL else SOURCES[source].module


def label_for(source):
    return VIRTUAL[source]["label"] if source in VIRTUAL else SOURCES[source].label


def relations(source, user):
    if source in VIRTUAL:
        return []
    table_to_source = {s.model.__tablename__: name for name, s in SOURCES.items() if not s.admin or user.role == "admin"}
    result = []
    for child, spec in SOURCES.items():
        if spec.admin and user.role != "admin":
            continue
        for name in spec.fields:
            for fk in spec.model.__table__.c[name].foreign_keys:
                parent = table_to_source.get(fk.column.table.name)
                if not parent or fk.column.name != "id":
                    continue
                if child == source:
                    result.append({"source": parent, "via": name, "direction": "parent"})
                if parent == source:
                    result.append({"source": child, "via": name, "direction": "children"})
    return result


def catalog(user, module="", source=""):
    names = all_sources(user, module)
    if source:
        visible(source, user)
        if module and module_for(source) != module:
            fail("INVALID_SOURCE", "该数据源不属于指定模块。")
        names = [source]
    rows = []
    for key in names:
        item = {"source": key, "module": module_for(key), "label": label_for(key)}
        if source:
            if key in VIRTUAL:
                item["fields"] = [{"name": f, "type": "number" if f == "di_score" else "boolean" if f == "overdue" else "integer" if f in ("snapshot_id", "plan_version_id", "merged_build_id") else "value" if f == "value" else "string"} for f in fields_for(key)]
            else:
                item["fields"] = [{"name": f, "type": str(SOURCES[key].model.__table__.c[f].type),
                                    "description": SOURCES[key].model.__table__.c[f].comment or ""} for f in fields_for(key)]
            item["relations"] = relations(key, user)
        rows.append(item)
    return {"api_version": API_VERSION, "modules": MODULES, "sources": rows,
            "read_only": True, "max_page_size": 100, "max_text_chunk": 20000,
            "notes": ["先查目录，再按 source 查询；多条筛选条件按 AND 组合。", "有 has_more 时继续分页；长字段通过 field 接口完整分段读取。",
                      "问题单默认每个项目最新快照，关闭单不会出现在当天未关闭快照中。", "附件提供业务元数据与下载入口；不解析 PDF/Word/图片正文。"]}


def scoped_query(db, source, user):
    spec = SOURCES[source]
    model = spec.model
    q = db.query(model)
    if spec.scope == "notifications":
        q = q.filter(or_(model.recipient_id == user.id, model.recipient_id.is_(None)))
    elif spec.scope == "user_id":
        q = q.filter(model.user_id == user.id)
    return q


def convert(column, value):
    if value is None:
        return None
    try:
        kind = column.type
        if isinstance(kind, Boolean):
            if isinstance(value, bool):
                return value
            if str(value).lower() in ("true", "1", "false", "0"):
                return str(value).lower() in ("true", "1")
            raise ValueError
        if isinstance(kind, Integer):
            if isinstance(value, bool) or str(value).strip() not in (str(int(value)), "+" + str(int(value))):
                raise ValueError
            return int(value)
        if isinstance(kind, Float):
            result = float(value)
            if not math.isfinite(result):
                raise ValueError
            return result
        if isinstance(kind, DateTime):
            result = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
            if column.name in AUDIT_DATES:
                result = local_to_utc(result)
            return result
        if isinstance(kind, Date):
            return date.fromisoformat(str(value))
        if not isinstance(value, (str, int, float, bool)):
            raise ValueError
        return str(value)
    except (ValueError, TypeError, OverflowError):
        fail("INVALID_FILTER", "筛选值与字段类型不符。日期使用 ISO 日期/时间，布尔值使用 true/false。")


def attr_for(source, name, user):
    model = SOURCES[source].model
    if source == "notifications" and name == "is_read":
        read = select(models.NotificationRead.id).where(models.NotificationRead.notification_id == model.id,
                                                        models.NotificationRead.user_id == user.id).exists()
        return case((model.recipient_id.is_(None), read), else_=model.is_read)
    return getattr(model, name)


def filter_query(q, source, request, user):
    model = SOURCES[source].model
    validate_fields(source, [f.field for f in request.filters])
    if request.keyword.strip():
        columns = [getattr(model, name) for name in SOURCES[source].fields
                   if isinstance(model.__table__.c[name].type, (String, Text, JSON))]
        q = q.filter(or_(False, *[cast(c, String).contains(request.keyword.strip(), autoescape=True) for c in columns]))
    for f in request.filters:
        column = model.__table__.c[f.field]
        attr = attr_for(source, f.field, user)
        if f.op in ("contains", "not_contains"):
            if not isinstance(f.value, str):
                fail("INVALID_FILTER", "contains 筛选值必须为字符串。")
            expression = cast(attr, String).contains(f.value, autoescape=True)
            q = q.filter(~expression if f.op == "not_contains" else expression)
        elif f.op == "is_null":
            if not isinstance(f.value, bool):
                fail("INVALID_FILTER", "is_null 筛选值必须为布尔值。")
            q = q.filter(attr.is_(None) if f.value else attr.is_not(None))
        elif f.op == "in":
            if not isinstance(f.value, list) or len(f.value) > 100:
                fail("INVALID_FILTER", "in 筛选值必须是最多100个值的数组。")
            values = [convert(column, v) for v in f.value]
            q = q.filter(or_(attr.in_([v for v in values if v is not None]), attr.is_(None)) if None in values else attr.in_(values))
        else:
            value = convert(column, f.value)
            if f.op in ("gt", "gte", "lt", "lte") and value is None:
                fail("INVALID_FILTER", "范围比较不能使用 null。")
            expressions = {"eq": lambda: attr == value, "ne": lambda: attr != value,
                           "gt": lambda: attr > value, "gte": lambda: attr >= value,
                           "lt": lambda: attr < value, "lte": lambda: attr <= value}
            q = q.filter(expressions[f.op]())
    return q


def scalar(value, field=""):
    if isinstance(value, datetime):
        return iso_local(value) if field in AUDIT_DATES else value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return value


def as_record(row, source):
    result = {f: scalar(getattr(row, f), f) for f in SOURCES[source].fields}
    if source == "machine_licenses":
        result["download_url"] = f"/api/licenses/{row.id}/download" if row.file_name else None
    elif source == "machine_license_files":
        result["download_url"] = f"/api/licenses/{row.license_id}/files/{row.id}/download"
    elif source == "handbook_items":
        result["download_url"] = f"/api/handbook/items/{row.id}/download" if row.file_name else None
    elif source == "customer_extra_values":
        result["download_url"] = f"/api/customer-extra/values/{row.id}/attachment" if row.file_name else None
    elif source == "special_contents" and row.panorama_image_name:
        result["download_url"] = f"/api/specials/{row.special_id}/panorama"
    elif source == "project_formation_image" and row.image_name:
        result["download_url"] = "/api/project-formation/image"
    return result


def serialize(db, row, source, user):
    result = as_record(row, source)
    if source == "notifications" and row.recipient_id is None:
        result["is_read"] = db.query(models.NotificationRead.id).filter_by(notification_id=row.id, user_id=user.id).first() is not None
    return result


def preview(record, source, selected=None):
    fields = selected or fields_for(source)
    result = {f: record.get(f) for f in fields}
    if "download_url" in record:
        result["download_url"] = record["download_url"]
    long_fields = []
    for key, value in list(result.items()):
        serialized = json.dumps(value, ensure_ascii=False) if isinstance(value, (list, dict)) else value
        if isinstance(serialized, str) and len(serialized) > 800:
            result[key] = serialized[:800]
            long_fields.append({"field": key, "total_characters": len(serialized), "read_with": "read_project_field"})
    if long_fields:
        result["_long_fields"] = long_fields
    return result


def page(items, total, request, **extra):
    return {"items": items, "total": total, "returned": len(items), "offset": request.offset,
            "has_more": request.offset + len(items) < total, **extra}


def _snapshot_rows(snapshot):
    # Do not call issues._snapshot_root(): that GET helper creates directories.
    from routers.config import _load
    cfg = _load()
    root = Path(cfg.get("issue_snapshot_dir") or Path(__file__).parent / "data" / "issue_snapshots").resolve()
    try:
        path = (root / (snapshot.data_file or "")).resolve()
        if not snapshot.data_file or not path.is_relative_to(root) or not path.is_file():
            raise ValueError
        rows = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(rows, list) or any(not isinstance(r, dict) for r in rows):
            raise ValueError
        return rows, len(rows) == snapshot.total
    except (OSError, ValueError, TypeError):
        return [], False


def virtual_records(db, source, request):
    from routers.config import _load
    if source == "project_settings":
        cfg = _load()
        return [{"id": key, "value": cfg[key]} for key in PUBLIC_SETTINGS if key in cfg], []
    from routers._issue_source import is_overdue, row_score
    q = db.query(models.IssueSnapshot)
    for f in request.filters:
        if f.field in ("project", "snapshot_date", "snapshot_id") and f.op in ("eq", "in"):
            attr = getattr(models.IssueSnapshot, "id" if f.field == "snapshot_id" else f.field)
            q = q.filter(attr.in_(f.value) if f.op == "in" and isinstance(f.value, list) else attr == f.value)
    if request.record_id.startswith("snapshot:"):
        parts = request.record_id.split(":")
        if len(parts) != 3 or not all(x.isdigit() for x in parts[1:]):
            fail("INVALID_ID", "问题单记录ID格式无效。")
        q = q.filter(models.IssueSnapshot.id == int(parts[1]))
    snapshots = q.order_by(models.IssueSnapshot.project, models.IssueSnapshot.snapshot_date.desc(), models.IssueSnapshot.id.desc()).all()
    history_requested = request.record_id or any(f.field in ("snapshot_date", "snapshot_id") for f in request.filters)
    if not history_requested:
        latest = {}
        for snapshot in snapshots:
            latest.setdefault(snapshot.project, snapshot)
        snapshots = list(latest.values())
    tracks = {(r.project, r.issue_id): r for r in db.query(models.IssueTrack).all()}
    records, warnings = [], []
    for snapshot in snapshots:
        rows, complete = _snapshot_rows(snapshot)
        if not complete:
            warnings.append({"project": snapshot.project, "snapshot_date": snapshot.snapshot_date,
                             "code": "SNAPSHOT_DETAIL_INCOMPLETE", "expected": snapshot.total, "available": len(rows)})
        for index, row in enumerate(rows):
            record = {f: row.get(f, "") for f in RAW_ISSUE_FIELDS}
            record.update(id=f"snapshot:{snapshot.id}:{index}", project=snapshot.project, snapshot_id=snapshot.id,
                          snapshot_date=snapshot.snapshot_date, di_score=row_score(row), overdue=is_overdue(row))
            track = tracks.get((snapshot.project, str(row.get("issue_id", ""))))
            for output, field in (("track_owner_group", "owner_group"), ("track_progress", "progress"), ("merge_status", "merge_status"),
                                  ("plan_version", "plan_version"), ("plan_version_id", "plan_version_id"), ("merged_build", "merged_build"), ("merged_build_id", "merged_build_id")):
                record[output] = getattr(track, field) if track else None
            records.append(record)
    if not snapshots and not db.query(models.IssueSnapshot.id).first():
        projects = [f.value for f in request.filters if f.field == "project" and f.op == "eq"]
        if any(project != "Excel历史报表" for project in projects):
            return [], [{"code": "NO_SNAPSHOTS", "message": "指定项目尚无已采集快照，不能据此判断问题单数量为0。"}]
        from routers._issue_source import load_issue_raw
        rows, stamp, note = load_issue_raw()
        if rows is None:
            warnings.append({"code": "NO_ISSUE_DATA", "message": note or "尚无问题单采集数据。"})
        else:
            for i, row in enumerate(rows):
                record = {f: row.get(f, "") for f in RAW_ISSUE_FIELDS}
                record.update(id=f"excel:{i}", project="Excel历史报表", snapshot_id=None, snapshot_date=stamp, di_score=row_score(row), overdue=is_overdue(row))
                records.append(record)
    if not snapshots and not records and any(f.field in ("project", "snapshot_id", "snapshot_date") for f in request.filters):
        warnings.append({"code": "NO_SNAPSHOTS", "message": "指定项目/日期尚无已采集快照，不能据此判断问题单数量为0。"})
    return records, warnings


def memory_filter(records, source, request):
    validate_fields(source, [f.field for f in request.filters])
    for f in request.filters:
        if isinstance(f.value, (dict, list)) and f.op != "in":
            fail("INVALID_FILTER", "该筛选操作需要标量值。")
        if f.op == "in" and (not isinstance(f.value, list) or len(f.value) > 100):
            fail("INVALID_FILTER", "in 筛选值必须是最多100个值的数组。")
        def matches(r):
            v = r.get(f.field)
            if f.op in ("contains", "not_contains"):
                found = str(f.value).casefold() in str(v if v is not None else "").casefold()
                return not found if f.op == "not_contains" else found
            if f.op == "is_null":
                if not isinstance(f.value, bool):
                    fail("INVALID_FILTER", "is_null 需要布尔值。")
                return (v is None) == f.value
            if f.op == "in":
                return v in f.value
            if f.op == "eq":
                return v == f.value
            if f.op == "ne":
                return v != f.value
            if v is None or f.value is None:
                return False
            try:
                return {"gt": lambda: v > f.value, "gte": lambda: v >= f.value,
                        "lt": lambda: v < f.value, "lte": lambda: v <= f.value}[f.op]()
            except TypeError:
                fail("INVALID_FILTER", "筛选值与字段类型不符。")
        records = [r for r in records if matches(r)]
    needle = request.keyword.strip().casefold()
    if needle:
        records = [r for r in records if any(needle in str(v).casefold() for v in r.values())]
    return records


def _record(db, source, record_id, user):
    if not record_id:
        fail("INVALID_ID", "请使用列表或搜索结果中的记录id。")
    if source in VIRTUAL:
        rows, warnings = virtual_records(db, source, Query(source=source, record_id=record_id))
        record = next((r for r in rows if str(r["id"]) == record_id), None)
        if not record:
            fail("NOT_FOUND", "记录不存在或当前账号不可见。", 404)
        return record, warnings
    if not record_id.isdigit():
        fail("INVALID_ID", "该数据源的记录ID必须为正整数。")
    row = scoped_query(db, source, user).filter(SOURCES[source].model.id == int(record_id)).first()
    if row is None:
        fail("NOT_FOUND", "记录不存在或当前账号不可见。", 404)
    return serialize(db, row, source, user), []


def memory_sort_value(value):
    if value is None:
        return (0, 0, 0)
    if isinstance(value, (int, float)):
        return (1, 0, value)
    return (1, 1, json.dumps(value, ensure_ascii=False) if isinstance(value, (dict, list)) else str(value))


def list_records(db, request, user):
    source = request.source
    validate_fields(source, request.fields + ([request.order_by] if request.order_by else []))
    if source in VIRTUAL:
        records, warnings = virtual_records(db, source, request)
        records = memory_filter(records, source, request)
        key = request.order_by or "id"
        records.sort(key=lambda r: (memory_sort_value(r.get(key)), str(r["id"])), reverse=request.descending)
        total = len(records)
        records = records[request.offset:request.offset + request.limit]
    else:
        model = SOURCES[source].model
        q = filter_query(scoped_query(db, source, user), source, request, user)
        total = q.count()
        order = attr_for(source, request.order_by or "id", user)
        rows = q.order_by(order.desc() if request.descending else order.asc(), model.id).offset(request.offset).limit(request.limit).all()
        records, warnings = [serialize(db, r, source, user) for r in rows], []
    return page([preview(r, source, request.fields) for r in records], total, request,
                source=source, warnings=warnings, complete=not warnings)


def summary(db, request, user):
    source = request.source
    validate_fields(source, request.group_by + ([request.metric_field] if request.metric != "count" else []))
    if request.metric != "count" and not request.metric_field:
        fail("INVALID_FIELD", "数值统计需要 metric_field。")
    if source in VIRTUAL:
        rows, warnings = virtual_records(db, source, request)
        rows = memory_filter(rows, source, request)
        buckets = defaultdict(list)
        for row in rows:
            key = tuple(json.dumps(row.get(f), ensure_ascii=False) for f in request.group_by)
            buckets[key].append(row)
        if not request.group_by and not rows:
            buckets[()] = []
        output = []
        for key, items in sorted(buckets.items()):
            if request.metric == "count":
                value = len(items)
            else:
                if request.metric_field != "di_score":
                    fail("INVALID_FIELD", "此虚拟数据源仅 di_score 支持数值统计。")
                values = [float(r[request.metric_field]) for r in items if r.get(request.metric_field) is not None]
                value = (sum(values) if request.metric == "sum" else sum(values) / len(values) if request.metric == "avg" else min(values) if request.metric == "min" else max(values)) if values else None
            output.append({**{f: json.loads(v) for f, v in zip(request.group_by, key)}, "value": value})
        return page(output[request.offset:request.offset + request.limit], len(output), request,
                    source=source, matching_records=len(rows), metric=request.metric, warnings=warnings, complete=not warnings)
    model = SOURCES[source].model
    q = filter_query(scoped_query(db, source, user), source, request, user)
    count = q.count()
    groups = [attr_for(source, f, user) for f in request.group_by]
    if request.metric == "count":
        expression = func.count(model.id)
    else:
        column = model.__table__.c[request.metric_field]
        if not isinstance(column.type, (Integer, Float)) or isinstance(column.type, Boolean):
            fail("INVALID_FIELD", "数值统计仅支持数字字段。")
        expression = getattr(func, request.metric)(getattr(model, request.metric_field))
    grouped = q.with_entities(*groups, expression.label("value"))
    if groups:
        grouped = grouped.group_by(*groups)
    total = grouped.count() if groups else 1
    rows = grouped.order_by(*groups).offset(request.offset).limit(request.limit).all()
    items = [{**{f: scalar(row[i], f) for i, f in enumerate(request.group_by)}, "value": row[-1]} for row in rows]
    return page(items, total, request, source=source, matching_records=count, metric=request.metric, complete=True)


def search(db, request, user):
    if not request.keyword.strip():
        fail("INVALID_FILTER", "全局搜索需要关键词。")
    names = [request.source] if request.source else all_sources(user, request.module)
    remaining_offset, results, total, warnings = request.offset, [], 0, []
    for source in names:
        visible(source, user)
        sub = Query(source=source, keyword=request.keyword, offset=0, limit=request.limit)
        if source in VIRTUAL:
            records, notes = virtual_records(db, source, sub)
            records = memory_filter(records, source, sub)
            count = len(records)
            warnings.extend(notes)
        else:
            q = filter_query(scoped_query(db, source, user), source, sub, user)
            count = q.count()
        total += count
        if remaining_offset >= count:
            remaining_offset -= count
            continue
        size = request.limit - len(results)
        if size <= 0:
            continue
        if source in VIRTUAL:
            found = records[remaining_offset:remaining_offset + size]
        else:
            model = SOURCES[source].model
            found = [serialize(db, r, source, user) for r in q.order_by(model.id).offset(remaining_offset).limit(size).all()]
        for record in found:
            # Search results are compact; detail/field tools retain access to every field.
            selected = [f for f in fields_for(source) if f == "id" or f in ("name", "title", "content", "description", "machine_id", "battlefield", "code", "version_no", "req_no", "ar_no", "owner", "status", "project", "issue_id", "snapshot_date", "label", "entity_title", "full_name")]
            results.append({"source": source, "label": label_for(source), "record": preview(record, source, selected or ["id"])})
        remaining_offset = 0
    return page(results, total, request, warnings=warnings, complete=not warnings)


def execute(db, request, user):
    if request.action == "search":
        return search(db, request, user)
    if request.action == "issue_analysis":
        from mcp_issue_analysis import analyze
        return analyze(db, request)
    visible(request.source, user)
    if request.action == "list":
        return list_records(db, request, user)
    if request.action == "summary":
        return summary(db, request, user)
    record, warnings = _record(db, request.source, request.record_id, user)
    if request.action == "field":
        validate_fields(request.source, [request.field])
        value = record[request.field]
        text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
        chunk = text[request.text_offset:request.text_offset + request.text_limit]
        return {"source": request.source, "record_id": request.record_id, "field": request.field,
                "text": chunk, "offset": request.text_offset, "total_characters": len(text),
                "has_more": request.text_offset + len(chunk) < len(text), "warnings": warnings}
    links = relations(request.source, user)
    if request.action == "related":
        visible(request.related_source, user)
        matches = [r for r in links if r["source"] == request.related_source and (not request.via or r["via"] == request.via)
                   and (not request.direction or r["direction"] == request.direction)]
        if len(matches) != 1:
            fail("INVALID_RELATION", "关联不存在或存在多条关联，请从记录 relations 中指定 via 和 direction。")
        link = matches[0]
        field = link["via"] if link["direction"] == "children" else "id"
        value = record["id"] if link["direction"] == "children" else record.get(link["via"])
        if value is None:
            return page([], 0, request, source=request.related_source, complete=True)
        sub = request.model_copy(update={"source": request.related_source, "filters": [Filter(field=field, value=value), *request.filters]})
        return list_records(db, sub, user)
    return {"source": request.source, "record": preview(record, request.source), "relations": links,
            "warnings": warnings, "complete": not warnings}
