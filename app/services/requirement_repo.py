# -*- coding: utf-8 -*-
"""需求数据访问层：所有「读需求」的入口都经过这里，可见性过滤唯一在此注入。
视图 / 报表 / 导出 / 通知接收人判定一律调用本模块，杜绝散落的越权缺口。"""
from flask import abort
from datetime import date
from sqlalchemy import or_

from app.extensions import db
from app.models import Requirement, User, Claim
from app.services.visibility import (
    visible_factory_ids, can_view_requirement, assigned_project_ids, member_project_ids,
)

STATUS_ORDER = ["pending", "approved", "rejected", "in_progress", "done"]


def scope(user):
    """返回已按用户可见性过滤的 Requirement 查询（未执行）。

    - admin / 审核所有项目的经理：看全部。
    - 仅审核指派项目的经理：可见范围 = 本工厂 ∪ 被指派到的项目（跨工厂项目也算）。
    - member：只看本工厂。"""
    fids = visible_factory_ids(user)
    q = Requirement.query
    if fids is None:
        return q
    conds = [Requirement.factory_id.in_(fids)]
    pids = assigned_project_ids(user)
    if pids:
        conds.append(Requirement.project_id.in_(pids))
    # 成员归属的项目也可跨厂查看
    mpids = member_project_ids(user)
    if mpids:
        conds.append(Requirement.project_id.in_(mpids))
    return q.filter(or_(*conds))


def active_scope(user, include_archived=False):
    """日常列表使用的查询：可见性过滤 + 排除软删/撤回；默认排除已归档。"""
    q = scope(user).filter(Requirement.is_deleted != 1, Requirement.withdrawn != 1)
    if not include_archived:
        q = q.filter(Requirement.archived != 1)
    return q


def get_visible_or_404(rid, user):
    """按 ID 取需求；不存在 404，越权 403。供详情与所有需求动作复用。
    软删需求对普通用户不可见；管理员可在回收站处理。"""
    r = db.session.get(Requirement, rid)
    if r is None:
        abort(404)
    if r.is_deleted == 1 and user.role not in ("admin", "manager"):
        abort(404)
    if not can_view_requirement(user, r):
        abort(403)
    return r


def by_statuses(user, statuses):
    return active_scope(user).filter(Requirement.status.in_(statuses)) \
        .order_by(Requirement.id.desc()).all()


def dashboard_base(user):
    """供仪表盘聚合使用的已过滤查询。"""
    return active_scope(user)


# --------------------------------------------------------------------------- #
# 全局搜索 + 多维筛选（阶段2）：可见性 + 软删/撤回隔离始终生效
# filters 支持的键：q, status(可多值), priority, category, factory_id,
#                  assignee_id, date_from, date_to
# 说明：成员只能看本工厂，factory_id 过滤对成员无效（scope 已兜底）；
#       manager/admin 传 factory_id 才生效。
# --------------------------------------------------------------------------- #
def filtered(user, filters=None):
    filters = filters or {}
    include_archived = bool(filters.get("include_archived"))
    q = active_scope(user, include_archived=include_archived)

    q_text = (filters.get("q") or "").strip().lower()
    if q_text:
        q = q.filter(or_(
            Requirement.title.ilike(f"%{q_text}%"),
            Requirement.description.ilike(f"%{q_text}%"),
            Requirement.scene.ilike(f"%{q_text}%"),
            Requirement.expect.ilike(f"%{q_text}%"),
            Requirement.submitter.has(User.display_name.ilike(f"%{q_text}%")),
        ))

    status = filters.get("status")
    if status:
        if isinstance(status, str):
            status = [s for s in status.split(",") if s]
        if status:
            q = q.filter(Requirement.status.in_(status))

    priority = filters.get("priority")
    if priority:
        q = q.filter(Requirement.priority == priority)

    category = filters.get("category")
    if category:
        q = q.filter(Requirement.category == category)

    project_id = filters.get("project_id")
    if project_id:
        q = q.filter(Requirement.project_id == int(project_id))

    # 工厂筛选仅对事业部角色（可见全部）有意义
    if visible_factory_ids(user) is None:
        fid = filters.get("factory_id")
        if fid:
            q = q.filter(Requirement.factory_id == int(fid))

    assignee_id = filters.get("assignee_id")
    if assignee_id:
        q = q.join(Claim).filter(Claim.user_id == int(assignee_id))

    date_from = filters.get("date_from")
    if date_from:
        q = q.filter(Requirement.deadline >= date_from)
    date_to = filters.get("date_to")
    if date_to:
        q = q.filter(Requirement.deadline <= date_to)

    return q


def boards_lists(user, filters=None, cap=100):
    """返回看板五列 + 逾期列（均已按筛选条件过滤）。

    cap：每列最多取最近 N 条，避免事业部级数据量下整页加载过慢；
    返回真实总数 totals 供模板提示「仅显示最近 N 条」。小数据量（≤cap）行为不变。
    """
    base = filtered(user, filters)

    def _col(statuses):
        if isinstance(statuses, (list, tuple)):
            q = base.filter(Requirement.status.in_(statuses))
        else:
            q = base.filter(Requirement.status == statuses)
        total = q.count()
        items = q.order_by(Requirement.id.desc()).limit(cap).all()
        return items, total

    collect, collect_total = _col(["pending", "rejected"])
    pool, pool_total = _col("approved")
    doing, doing_total = _col("in_progress")
    done, done_total = _col("done")
    today = date.today().isoformat()
    delayed_q = base.filter(
        Requirement.status.notin_(["done", "rejected"]),
        Requirement.deadline.isnot(None),
        Requirement.deadline < today,
    )
    delayed_total = delayed_q.count()
    delayed = delayed_q.order_by(Requirement.deadline).limit(cap).all()
    return dict(
        collect=collect, pool=pool, doing=doing, done=done, delayed=delayed,
        totals=dict(collect=collect_total, pool=pool_total, doing=doing_total,
                    done=done_total, delayed=delayed_total),
        cap=cap,
    )
