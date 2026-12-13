"""机台版本履历与计划。版本/在网写入沿用现场版本的仅管理员权限。"""
import json
from datetime import date, datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, ConfigDict
from sqlalchemy.orm import Session, joinedload

import models
import schemas
from auth import require_admin
from database import get_db
from op_log import log_op
from timeutil import iso_local, CN_TZ

router = APIRouter(prefix='/api/machine-versions', tags=['machine-versions'])
ACTIVE = ('待升级', '升级中')


def _today():
    return datetime.now(CN_TZ).date()


class PlanInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    release_version_id: int
    planned_date: date
    owner: str = Field(min_length=1, max_length=128)
    note: str = Field(default='', max_length=10000)
    issue_ids: list[int] = Field(default_factory=list, max_length=100)
    version: int = 0


class ResultInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    version: int
    machine_version: int
    actual_date: date
    result: Literal['成功', '失败']
    note: str = Field(default='', max_length=10000)


class VersionInput(BaseModel):
    version: int


class NetworkItem(BaseModel):
    id: int
    version: int


class NetworkInput(BaseModel):
    items: list[NetworkItem] = Field(min_length=1, max_length=1000)
    network_status: Literal['待确认', '在网', '厂内', '已退网']


class ShippingInput(BaseModel):
    items: list[NetworkItem] = Field(min_length=1, max_length=1000)
    is_shipped: bool


def _machine(db, mid):
    m = db.get(models.CustomerStatus, mid)
    if not m:
        raise HTTPException(404, '机台不存在')
    return m


def _record(db, mid, rid, kind='plan'):
    row = db.query(models.MachineVersionRecord).filter_by(id=rid, machine_status_id=mid, kind=kind).first()
    if not row:
        raise HTTPException(404, '升级记录不存在')
    return row


def _claim(db, cls, row_id, version):
    if not db.query(cls).filter_by(id=row_id, version=version).update({'version': version + 1}, synchronize_session=False):
        db.rollback()
        raise HTTPException(409, '数据已被他人修改，请刷新后重试')


def unique_release(db, name):
    rows = db.query(models.ReleaseVersion).filter_by(version_no=(name or '').strip()).limit(2).all()
    return rows[0] if len(rows) == 1 else None


def record_registration_change(db, m, old, user):
    """旧入口仍可更正现场版本，但修改时间不能冒充实际升级日期。"""
    release = unique_release(db, m.field_version)
    m.field_release_version_id = release.id if release else None
    if old == m.field_version:
        return
    db.add(models.MachineVersionRecord(machine_status_id=m.id, kind='correction',
        from_version=old or '', target_version=m.field_version or '', release_version_id=m.field_release_version_id,
        project_name=release.major_version.project.name if release and release.major_version.project else '',
        major_version_id=release.major_version_id if release else None,
        major_version_no=release.major_version.version_no if release and release.major_version else '',
        status='登记更正', verification='不适用', operator=user.username,
        note='现场版本登记更正；实际升级日期未记录，不作为升级完成记录。'))


def _out(row):
    fields = ('id', 'machine_status_id', 'kind', 'plan_id', 'release_version_id', 'major_version_id', 'major_version_no', 'project_name', 'from_version',
              'target_version', 'planned_date', 'actual_date', 'owner', 'status', 'verification', 'note', 'version', 'operator')
    result = {k: getattr(row, k) for k in fields}
    result.update(issue_ids=json.loads(row.issue_ids_json or '[]'), changes=json.loads(row.changes_json or '[]'),
                  created_at=iso_local(row.created_at))
    result['overdue'] = row.kind == 'plan' and row.status in ACTIVE and bool(row.planned_date) and row.planned_date < _today().isoformat()
    return result


def _release(db, rid):
    release = db.get(models.ReleaseVersion, rid)
    if not release:
        raise HTTPException(400, '请选择版本管理中的发布版本')
    return release


def _validate_plan(db, mid, p):
    if not p.owner.strip():
        raise HTTPException(400, '请填写责任人')
    if p.issue_ids:
        valid = {r.id for r in db.query(models.CustomerIssue).filter_by(machine_status_id=mid).filter(models.CustomerIssue.id.in_(p.issue_ids))}
        if valid != set(p.issue_ids):
            raise HTTPException(400, '关联问题必须属于当前机台')


def _save_log(db, user, request, action, mid):
    db.commit()
    log_op(db, action=action, target='机台版本管理', target_id=mid, user=user, request=request)


@router.patch('/network')
def network(p: NetworkInput, request: Request, db: Session = Depends(get_db), user=Depends(require_admin)):
    if len({x.id for x in p.items}) != len(p.items):
        raise HTTPException(400, '机台不可重复')
    for x in p.items:
        m = _machine(db, x.id)
        _claim(db, models.CustomerStatus, x.id, x.version)
        m.network_status = p.network_status
    _save_log(db, user, request, f'批量标记在网情况：{p.network_status}', p.items[0].id)
    return {'ok': True}


@router.get('/distribution')
def distribution(project: str = '', customer: str = '', model: str = '', db: Session = Depends(get_db)):
    releases = db.query(models.ReleaseVersion).options(joinedload(models.ReleaseVersion.major_version).joinedload(models.MajorVersion.project)).all()
    by_id = {r.id: r for r in releases}
    majors = db.query(models.MajorVersion).options(joinedload(models.MajorVersion.project)).all()
    major_by_id = {m.id: m for m in majors}
    major_by_name = {}
    for major in majors:
        major_by_name.setdefault(major.version_no, []).append(major)
    by_name = {}
    for r in releases:
        by_name.setdefault(r.version_no, []).append(r)
    records = db.query(models.MachineVersionRecord).order_by(models.MachineVersionRecord.id).all()
    latest, plans, identities = {}, {}, {}
    for r in records:
        if r.kind == 'correction' or (r.kind == 'upgrade' and r.status == '成功'):
            identities[r.machine_status_id] = r
        if r.kind == 'upgrade' and r.status == '成功':
            if r.actual_date >= latest.get(r.machine_status_id, ''):
                latest[r.machine_status_id] = r.actual_date
        if r.kind == 'plan' and r.status in ACTIVE:
            plans.setdefault(r.machine_status_id, []).append(r)
    rows, groups = [], {}
    for m in db.query(models.CustomerStatus).order_by(models.CustomerStatus.machine_id).all():
        rv = by_id.get(m.field_release_version_id)
        snapshot = identities.get(m.id)
        snapshot = snapshot if snapshot and snapshot.target_version == m.field_version else None
        if not rv and not snapshot and len(by_name.get(m.field_version, [])) == 1:
            rv = by_name[m.field_version][0]
        mv = rv.major_version if rv else (major_by_id.get(snapshot.major_version_id) if snapshot else None)
        if not mv and not (snapshot and (snapshot.project_name or snapshot.major_version_no)) and len(major_by_name.get(m.field_version, [])) == 1:
            mv = major_by_name[m.field_version][0]
        major_no = mv.version_no if mv else (snapshot.major_version_no if snapshot else '')
        project_name = mv.project.name if mv and mv.project else (snapshot.project_name if snapshot and snapshot.project_name else '未关联项目')
        key = f'major:{mv.id}' if mv else (f'major-snapshot:{project_name}:{major_no}' if major_no else f'major-unknown:{project_name}')
        if (project and project != project_name) or (customer and customer != m.battlefield) or (model and model != m.model):
            continue
        next_plan = sorted(plans.get(m.id, []), key=lambda p: (p.planned_date, p.id))
        item = schemas.CustomerStatusOut.model_validate(m).model_dump(mode='json')
        item.update(project_name=project_name, group_key=key, major_version_no=major_no,
                    major_version_id=mv.id if mv else None, latest_upgrade_date=latest.get(m.id, ''),
                    next_plan=_out(next_plan[0]) if next_plan else None)
        rows.append(item)
        if m.is_shipped is True:
            group = groups.setdefault(key, dict(key=key, version=major_no, project_name=project_name,
                                               label=f'{project_name} / {major_no or "未关联大版本"}', count=0))
            group['count'] += 1
    shipped = [m for m in rows if m['is_shipped'] is True]
    return {'groups': sorted(groups.values(), key=lambda g: (g['project_name'], g['version'])),
            'machines': rows, 'total': len(shipped), 'known_count': sum(bool(m['major_version_no']) for m in shipped),
            'unconfirmed_count': sum(m['is_shipped'] is None for m in rows)}


@router.patch('/shipping')
def shipping(p: ShippingInput, request: Request, db: Session = Depends(get_db), user=Depends(require_admin)):
    if len({x.id for x in p.items}) != len(p.items):
        raise HTTPException(400, '机台不可重复')
    for item in p.items:
        machine = _machine(db, item.id)
        _claim(db, models.CustomerStatus, item.id, item.version)
        machine.is_shipped = p.is_shipped
    _save_log(db, user, request, '批量标记发货状态：' + ('已发货' if p.is_shipped else '未发货'), p.items[0].id)
    return {'ok': True}


@router.get('/{mid}')
def detail(mid: int, db: Session = Depends(get_db)):
    m = _machine(db, mid)
    records = db.query(models.MachineVersionRecord).filter_by(machine_status_id=mid).order_by(models.MachineVersionRecord.id.desc()).all()
    from routers.customer_issues import _serialize
    issues = db.query(models.CustomerIssue).filter_by(machine_status_id=mid).all()
    return {'machine': schemas.CustomerStatusOut.model_validate(m), 'plans': [_out(r) for r in records if r.kind == 'plan'],
            'history': [_out(r) for r in records if r.kind != 'plan'], 'issues': [_serialize(i, machine=m) for i in issues]}


@router.post('/{mid}/plans')
def create_plan(mid: int, p: PlanInput, request: Request, db: Session = Depends(get_db), user=Depends(require_admin)):
    m = _machine(db, mid)
    rv = _release(db, p.release_version_id)
    _validate_plan(db, mid, p)
    if rv.id == m.field_release_version_id or (rv.version_no == m.field_version and unique_release(db, m.field_version)):
        raise HTTPException(400, '目标版本与当前实际版本相同')
    row = models.MachineVersionRecord(machine_status_id=mid, kind='plan', release_version_id=rv.id,
        target_version=rv.version_no, project_name=rv.major_version.project.name if rv.major_version.project else '',
        major_version_id=rv.major_version_id, major_version_no=rv.major_version.version_no,
        planned_date=p.planned_date.isoformat(), owner=p.owner.strip(), note=p.note,
        issue_ids_json=json.dumps(list(dict.fromkeys(p.issue_ids))), operator=user.username)
    db.add(row)
    _save_log(db, user, request, '新增升级计划', mid)
    return _out(row)


@router.put('/{mid}/plans/{rid}')
def update_plan(mid: int, rid: int, p: PlanInput, request: Request, db: Session = Depends(get_db), user=Depends(require_admin)):
    row = _record(db, mid, rid)
    if row.status not in ACTIVE:
        raise HTTPException(400, '已执行或取消的计划不能修改')
    _validate_plan(db, mid, p)
    rv = _release(db, p.release_version_id)
    _claim(db, models.MachineVersionRecord, rid, p.version)
    changes = json.loads(row.changes_json or '[]')
    changes.append({'at': iso_local(datetime.utcnow()), 'operator': user.username,
                    'old_date': row.planned_date, 'new_date': p.planned_date.isoformat(),
                    'old_version': row.target_version, 'new_version': rv.version_no,
                    'old_owner': row.owner, 'new_owner': p.owner.strip(), 'old_note': row.note, 'new_note': p.note})
    row.release_version_id, row.target_version = rv.id, rv.version_no
    row.project_name = rv.major_version.project.name if rv.major_version.project else ''
    row.major_version_id, row.major_version_no = rv.major_version_id, rv.major_version.version_no
    row.planned_date, row.owner, row.note = p.planned_date.isoformat(), p.owner.strip(), p.note
    row.issue_ids_json, row.changes_json = json.dumps(list(dict.fromkeys(p.issue_ids))), json.dumps(changes, ensure_ascii=False)
    _save_log(db, user, request, '调整升级计划', mid)
    db.refresh(row)
    return _out(row)


@router.post('/{mid}/plans/{rid}/result')
def result(mid: int, rid: int, p: ResultInput, request: Request, db: Session = Depends(get_db), user=Depends(require_admin)):
    m, plan = _machine(db, mid), _record(db, mid, rid)
    if plan.status not in ACTIVE:
        raise HTTPException(409, '该计划已登记结果，请刷新')
    if p.actual_date > _today():
        raise HTTPException(400, '实际升级日期不能晚于今天')
    last = db.query(models.MachineVersionRecord).filter_by(machine_status_id=mid, kind='upgrade', status='成功').order_by(models.MachineVersionRecord.actual_date.desc()).first()
    if last and p.actual_date.isoformat() < last.actual_date:
        raise HTTPException(400, '实际日期不能早于最近一次成功升级，请核对')
    _claim(db, models.CustomerStatus, mid, p.machine_version)
    _claim(db, models.MachineVersionRecord, rid, p.version)
    row = models.MachineVersionRecord(machine_status_id=mid, kind='upgrade', plan_id=rid,
        from_version=m.field_version or '', target_version=plan.target_version, release_version_id=plan.release_version_id,
        project_name=plan.project_name, actual_date=p.actual_date.isoformat(), owner=plan.owner, status=p.result,
        major_version_id=plan.major_version_id, major_version_no=plan.major_version_no,
        verification='待验证' if p.result == '成功' else '不适用', note=p.note,
        issue_ids_json=plan.issue_ids_json, operator=user.username)
    db.add(row)
    plan.status = '待验证' if p.result == '成功' else '升级失败'
    if p.result == '成功':
        m.field_version, m.field_release_version_id = plan.target_version, plan.release_version_id
    _save_log(db, user, request, '登记实际升级结果', mid)
    return {'ok': True}


@router.post('/{mid}/plans/{rid}/verify')
def verify(mid: int, rid: int, p: VersionInput, request: Request, db: Session = Depends(get_db), user=Depends(require_admin)):
    plan = _record(db, mid, rid)
    if plan.status != '待验证':
        raise HTTPException(409, '当前计划不是待验证状态')
    _claim(db, models.MachineVersionRecord, rid, p.version)
    event = db.query(models.MachineVersionRecord).filter_by(machine_status_id=mid, plan_id=rid, kind='upgrade', status='成功').first()
    if not event:
        db.rollback()
        raise HTTPException(400, '缺少实际升级记录')
    event.verification, plan.status = '已通过', '已完成'
    _save_log(db, user, request, '确认现场验证', mid)
    return {'ok': True}


@router.post('/{mid}/plans/{rid}/cancel')
def cancel(mid: int, rid: int, p: VersionInput, request: Request, db: Session = Depends(get_db), user=Depends(require_admin)):
    row = _record(db, mid, rid)
    if row.status not in ACTIVE:
        raise HTTPException(409, '仅未执行的计划可以取消')
    _claim(db, models.MachineVersionRecord, rid, p.version)
    row.status = '已取消'
    _save_log(db, user, request, '取消升级计划', mid)
    return {'ok': True}
