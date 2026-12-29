"""Issue summaries/trends/flows without collection, cache writes, or mkdir."""
from sqlalchemy import func

import models
from mcp_query import _snapshot_rows, page
from routers._issue_source import SEVERITY_WEIGHTS, overdue_stats, row_score


def analyze(db, request):
    q = db.query(models.IssueSnapshot)
    if request.project:
        q = q.filter(models.IssueSnapshot.project == request.project)
    if request.analysis == "summary":
        latest = db.query(models.IssueSnapshot.project, func.max(models.IssueSnapshot.snapshot_date).label("date")).group_by(models.IssueSnapshot.project).subquery()
        q = q.join(latest, (models.IssueSnapshot.project == latest.c.project) & (models.IssueSnapshot.snapshot_date == latest.c.date))
    total = q.count()
    snapshots = q.order_by(models.IssueSnapshot.project, models.IssueSnapshot.snapshot_date, models.IssueSnapshot.id).offset(request.offset).limit(min(request.limit, 31)).all()
    items = []
    for snapshot in snapshots:
        stats = db.query(models.IssueSnapshotStat).filter_by(snapshot_id=snapshot.id).order_by(models.IssueSnapshotStat.dim_key).all()
        severity = [s for s in stats if s.dimension == "severity"]
        total_di = (round(sum(s.score for s in severity), 1) if severity and all(s.score is not None for s in severity)
                    else 0 if snapshot.total == 0 else None)
        group_stats = [s for s in stats if s.dimension == request.dimension]
        groups = [{"key": s.dim_key, "count": s.count, "di": s.score} for s in group_stats]
        item = {"project": snapshot.project, "snapshot_id": snapshot.id, "date": snapshot.snapshot_date,
                "total": snapshot.total, "di_total": total_di, "groups": groups[:100],
                "groups_total": len(groups), "groups_has_more": len(groups) > 100}
        if request.analysis == "summary":
            rows, complete = _snapshot_rows(snapshot)
            overdue, unknown = overdue_stats(rows)
            item.update(detail_complete=complete, available_records=len(rows), overdue=overdue if complete else None,
                        overdue_unknown=unknown if complete else None)
            if complete:
                item["di_total"] = round(sum(row_score(row) for row in rows), 1)
                aggregates = {}
                for row in rows:
                    key = row.get(request.dimension)
                    if not key:
                        continue
                    group = aggregates.setdefault(key, {"key": key, "count": 0, "di": 0.0})
                    group["count"] += 1
                    group["di"] = round(group["di"] + row_score(row), 1)
                groups = sorted(aggregates.values(), key=lambda g: g["key"])
                item.update(groups=groups[:100], groups_total=len(groups), groups_has_more=len(groups) > 100)
            else:
                item["warning"] = "快照明细缺失、损坏或条数不一致；总数和分组使用已保存统计，不能判断完整问题明细与超期情况。"
        elif request.analysis == "flow":
            previous = db.query(models.IssueSnapshot).filter(models.IssueSnapshot.project == snapshot.project,
                models.IssueSnapshot.snapshot_date < snapshot.snapshot_date).order_by(models.IssueSnapshot.snapshot_date.desc()).first()
            cached = db.query(models.IssueSnapshotFlow).filter_by(snapshot_id=snapshot.id).first()
            item.update(previous_date=previous.snapshot_date if previous else None, is_baseline=previous is None,
                        created=None, resolved=None, net=None)
            if previous is None:
                item["calculation"] = "首个快照作为存量基线，不计为当天新增。"
            elif cached and cached.prev_date == previous.snapshot_date and not cached.is_baseline:
                item.update(created=cached.created_count, resolved=cached.resolved_count,
                            net=cached.created_count - cached.resolved_count, calculation="已保存的相邻快照差分")
            else:
                current_rows, current_ok = _snapshot_rows(snapshot)
                previous_rows, previous_ok = _snapshot_rows(previous)
                if current_ok and previous_ok:
                    current_ids = {str(r.get("issue_id")) for r in current_rows if r.get("issue_id")}
                    previous_ids = {str(r.get("issue_id")) for r in previous_rows if r.get("issue_id")}
                    created, resolved = len(current_ids - previous_ids), len(previous_ids - current_ids)
                    item.update(created=created, resolved=resolved, net=created - resolved,
                                calculation="内存计算相邻快照差分，不写缓存")
                else:
                    item["warning"] = "缺少相邻快照完整明细且无可用差分缓存，新增/解决无法计算。"
        items.append(item)
    warnings = [] if total else [{"code": "NO_SNAPSHOTS", "message": "暂无所选范围的API快照。历史Excel可查询 issue_records 和 issue_report_daily；不能将未采集解释为零问题。"}]
    return page(items, total, request, analysis=request.analysis, dimension=request.dimension, warnings=warnings,
                di_weights=SEVERITY_WEIGHTS,
                notes=["仅查询已采集数据，不调用 DTS 或执行采集。", "快照中的问题单属于采集范围内当时未关闭的问题单。",
                       "解决表示从相邻快照消失，也可能是撤销或移出采集范围，不等同于确认修复。",
                       "groups_has_more 时，用 issue_snapshot_stats 按 snapshot_id/dimension 分页查询。"],
                complete=bool(total) and not any("warning" in item for item in items))
