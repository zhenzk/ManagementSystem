# -*- coding: utf-8 -*-
"""仪表盘数据聚合：KPI、状态/优先级分布、待我处理、周趋势、动态流。
纯 ORM 查询，无裸 SQL；图表 SVG 在服务内预渲染，模板只负责 |safe 注入。"""
from datetime import date, timedelta

from app.extensions import db
from app.models import Requirement, Subtask, Claim, User, OpLog, Project, ProjectMilestone
from app.services import requirement_repo as rq
from app.services.visibility import _sees_all, assigned_project_ids, member_project_ids
from app.utils import donut_svg, hbar_svg

STATUS_ORDER = ["pending", "approved", "planned", "rejected", "in_progress", "testing", "done", "closed"]
STATUS_NAMES = {"pending": "待经理审核", "approved": "已通过·待认领", "planned": "已排期",
                "rejected": "已驳回", "in_progress": "进行中", "testing": "测试/验收中",
                "done": "已完成", "closed": "已关闭"}
STATUS_COLORS = {"pending": "#f59e0b", "approved": "#3b82f6", "planned": "#0ea5e9", "rejected": "#ef4444",
                 "in_progress": "#8b5cf6", "testing": "#f97316", "done": "#10b981", "closed": "#64748b"}
PRIORITY_ORDER = ["高", "中", "低"]
PRIORITY_COLORS = {"高": "#ef4444", "中": "#3b82f6", "低": "#94a3b8"}


def _week_bounds():
    today = date.today()
    this_mon = today - timedelta(days=today.weekday())
    last_mon = this_mon - timedelta(weeks=1)
    return this_mon.isoformat(), last_mon.isoformat()


def _action_style(action):
    a = action or ""
    if "驳回" in a:
        return {"icon": "bi-x-circle-fill", "color": "#ef4444"}
    if "通过" in a:
        return {"icon": "bi-check-circle-fill", "color": "#10b981"}
    if "完成" in a:
        return {"icon": "bi-flag-fill", "color": "#10b981"}
    if "认领" in a:
        return {"icon": "bi-hand-index-thumb-fill", "color": "#6366f1"}
    if "子任务" in a:
        return {"icon": "bi-list-check", "color": "#8b5cf6"}
    if "提交" in a or "提报" in a:
        return {"icon": "bi-send-fill", "color": "#3b82f6"}
    if "登录" in a or "退出" in a:
        return {"icon": "bi-box-arrow-in-right", "color": "#94a3b8"}
    return {"icon": "bi-activity", "color": "#64748b"}


def dashboard_data(user):
    today = date.today().isoformat()

    base = rq.dashboard_base(user)
    base_ids = base.with_entities(Requirement.id)
    status_counts = dict(
        db.session.query(Requirement.status, db.func.count())
        .filter(Requirement.id.in_(base_ids)).group_by(Requirement.status).all()
    )
    priority_counts = dict(
        db.session.query(Requirement.priority, db.func.count())
        .filter(Requirement.id.in_(base_ids)).group_by(Requirement.priority).all()
    )
    by_status = {s: status_counts.get(s, 0) for s in STATUS_ORDER}
    by_priority = {p: priority_counts.get(p, 0) for p in PRIORITY_ORDER}

    overdue = base.filter(
        Requirement.status.notin_(["done", "closed", "rejected"]),
        Requirement.deadline.isnot(None),
        Requirement.deadline < today,
    ).order_by(Requirement.deadline).limit(6).all()

    total = base.count()
    active = by_status["in_progress"] + by_status["testing"] + by_status["done"] + by_status["closed"]
    done_rate = round((by_status["done"] + by_status["closed"]) * 100 / active, 1) if active else 0

    # 待我处理（按角色给出最有价值的下一步动作）
    attention = []
    if user.role in ("manager", "admin"):
        for r in base.filter_by(status="pending").order_by(Requirement.id.desc()).limit(6).all():
            attention.append({"kind": "review", "r": r,
                              "hint": "等待你审核"})
    else:
        for s in Subtask.query.filter_by(assignee_id=user.id).filter(
                Subtask.status.in_(["todo", "doing"])).order_by(Subtask.id).limit(6).all():
            attention.append({"kind": "task", "s": s, "r": s.requirement,
                              "hint": "待你推进" if s.status == "todo" else "进行中"})
        for c in Claim.query.filter_by(user_id=user.id, is_leader=1).all():
            if c.requirement.status == "in_progress" and len(attention) < 6:
                attention.append({"kind": "finish", "r": c.requirement,
                                  "hint": "可标记完成"})

    # 本周 vs 上周趋势
    this_mon, last_mon = _week_bounds()
    new_this = base.filter(Requirement.created_at >= this_mon).count()
    new_last = base.filter(Requirement.created_at >= last_mon,
                           Requirement.created_at < this_mon).count()
    done_this = base.filter(Requirement.completed_at >= this_mon).count()
    done_last = base.filter(Requirement.completed_at >= last_mon,
                            Requirement.completed_at < this_mon).count()

    project_q = Project.query.filter(Project.active == 1)
    milestone_q = ProjectMilestone.query.join(Project, Project.id == ProjectMilestone.project_id)
    blocked_q = Subtask.query.join(Requirement, Requirement.id == Subtask.req_id).filter(
        Requirement.is_deleted != 1,
        Requirement.withdrawn != 1,
        Requirement.archived != 1,
    )
    if not _sees_all(user):
        visible_pids = assigned_project_ids(user) | member_project_ids(user)
        if visible_pids:
            project_q = project_q.filter(Project.id.in_(visible_pids))
            milestone_q = milestone_q.filter(Project.id.in_(visible_pids))
            blocked_q = blocked_q.filter(Requirement.project_id.in_(visible_pids))
        else:
            project_q = project_q.filter(False)
            milestone_q = milestone_q.filter(False)
            blocked_q = blocked_q.filter(False)

    project_total = project_q.count()
    project_active = project_q.filter(Project.status.in_(["active", "paused"])).count()
    milestone_total = milestone_q.count()
    milestone_done = milestone_q.filter(ProjectMilestone.status == "done").count()
    milestone_rate = round(milestone_done * 100 / milestone_total, 1) if milestone_total else 0
    acceptance_total = by_status["testing"] + by_status["done"] + by_status["closed"]
    acceptance_pass = by_status["done"] + by_status["closed"]
    acceptance_rate = round(acceptance_pass * 100 / acceptance_total, 1) if acceptance_total else 0
    blocked_tasks = blocked_q.filter(Subtask.status == "blocked").count()

    # 动态流（仅加载日志涉及的用户，避免全表扫描）
    logs = OpLog.query.order_by(OpLog.id.desc()).limit(9).all()
    ref_uids = {o.user_id for o in logs}
    users_map = {u.id: u.display_name for u in
                 User.query.filter(User.id.in_(ref_uids)).all()} if ref_uids else {}
    activity = []
    for o in logs:
        activity.append({
            "name": users_map.get(o.user_id) or "系统",
            "action": o.action, "detail": o.detail or "",
            "time": o.created_at, **_action_style(o.action),
        })

    # 图表
    status_segments = [{"value": by_status[s], "color": STATUS_COLORS[s], "label": STATUS_NAMES[s]}
                       for s in STATUS_ORDER]
    status_donut = donut_svg(status_segments, center_value=total, center_label="需求总数")
    priority_segments = [{"value": by_priority[p], "color": PRIORITY_COLORS[p], "label": p}
                         for p in PRIORITY_ORDER]
    priority_bars = hbar_svg(priority_segments)
    status_legend = [(s, STATUS_NAMES[s], STATUS_COLORS[s], by_status[s]) for s in STATUS_ORDER]

    # 角色工作区：我的需求（提交/认领/被指派的未完结）+ 经理待审批
    mine_q = base.filter(
        db.or_(Requirement.submitter_id == user.id,
               Requirement.assignee_id == user.id,
               Requirement.claims.any(Claim.user_id == user.id))
    ).filter(Requirement.status.notin_(["done", "closed", "rejected"]))
    my_reqs = mine_q.order_by(Requirement.id.desc()).limit(6).all()
    my_reqs_total = mine_q.count()
    pending_count, pending_review = 0, []
    if user.role in ("manager", "admin"):
        pq = base.filter(Requirement.status == "pending")
        pending_count = pq.count()
        pending_review = pq.order_by(Requirement.created_at.asc()).limit(5).all()

    return dict(
        by_status=by_status, by_priority=by_priority, overdue=overdue,
        total=total, done_rate=done_rate, attention=attention,
        my_reqs=my_reqs, my_reqs_total=my_reqs_total,
        pending_count=pending_count, pending_review=pending_review,
        new_this=new_this, new_last=new_last, done_this=done_this, done_last=done_last,
        project_total=project_total, project_active=project_active,
        milestone_total=milestone_total, milestone_done=milestone_done,
        milestone_rate=milestone_rate, acceptance_rate=acceptance_rate,
        blocked_tasks=blocked_tasks,
        activity=activity, today=today, now=date.today().strftime("%Y-%m-%d %A"),
        status_donut=status_donut, priority_bars=priority_bars, status_legend=status_legend,
    )
