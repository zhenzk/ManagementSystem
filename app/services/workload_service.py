# -*- coding: utf-8 -*-
"""人员负载视图（排期看板的数据层）：按人 × 未来 N 周聚合任务量与预估工时。

产品定位：回答经理两个问题——
1. 「接下来每周谁手上有什么、多少人天」；
2. 「谁已经超载、谁还有余量」。

负载口径（v1）：
- 子任务为执行单元：未完成子任务按 deadline 落入对应周（件数 + estimate_hours 汇总）；
- 逾期子任务单独列示（deadline 已过且未完成）；
- 名下需求数 = 该成员被指派或主认领的未完结需求数（责任归属口径）。

可见性与报表一致：按查看者的工厂/数据范围收窄。
"""
from datetime import date, datetime, timedelta

from app.models import Requirement, Subtask, User, Claim
from app.services.visibility import visible_factory_ids

# 周负载阈值（小时）：达到即在看板上标色提示
WEEK_HOURS_WARN = 24
WEEK_HOURS_OVER = 40


def _monday(day):
    return day - timedelta(days=day.weekday())


def _week_label(start):
    return f"{start.month}/{start.day}"


def workload_data(user, weeks=4):
    """返回负载矩阵：成员行 × 周列，供视图直接渲染。

    结构：
    {
      "week_headers": [{label, start, end}],
      "rows": [{user, cells:[{count, hours, level}], total_hours, doing_reqs, overdue}],
      "warn": WEEK_HOURS_WARN, "over": WEEK_HOURS_OVER,
    }
    """
    today = date.today()
    w0 = _monday(today)
    week_starts = [w0 + timedelta(weeks=i) for i in range(weeks)]
    week_ends = [s + timedelta(weeks=1) for s in week_starts]  # 开区间
    week_headers = [dict(label=_week_label(s), start=s.isoformat(), end=(e - timedelta(days=1)).isoformat())
                    for s, e in zip(week_starts, week_ends)]

    # 成员范围：与详情页「负责人下拉」一致（本工厂可见 + 启用）
    q = User.query.filter(User.active == 1, User.employment_status != "offboarded")
    fids = visible_factory_ids(user)
    if fids is not None:
        q = q.filter(User.factory_id.in_(fids))
    members = q.order_by(User.role.desc(), User.id).all()
    id_to_user = {m.id: m for m in members}

    # 未完成子任务（随需求软删/撤回/归档过滤）
    sub_q = (Subtask.query.join(Requirement, Subtask.req_id == Requirement.id)
             .filter(Requirement.is_deleted != 1, Requirement.withdrawn != 1,
                     Requirement.archived != 1, Requirement.status.notin_(["done", "closed", "rejected"])))
    if fids is not None:
        sub_q = sub_q.filter(Requirement.factory_id.in_(fids))
    subs = sub_q.filter(Subtask.assignee_id.isnot(None),
                        Subtask.status != "done").all()

    # 未完结需求的指派责任人/主认领人（名下需求计数）
    req_q = Requirement.query.filter(
        Requirement.is_deleted != 1, Requirement.withdrawn != 1,
        Requirement.status.notin_(["done", "closed", "rejected"]))
    if fids is not None:
        req_q = req_q.filter(Requirement.factory_id.in_(fids))
    owners = {}
    for r in req_q.all():
        involved = set()
        if r.assignee_id:
            involved.add(r.assignee_id)
        leader = next((c for c in r.claims if c.is_leader), None)
        if leader:
            involved.add(leader.user_id)
        for uid in involved:
            owners[uid] = owners.get(uid, 0) + 1

    rows = []
    for m in members:
        cells = [dict(count=0, hours=0.0, level="") for _ in range(weeks)]
        total_hours = 0.0
        overdue = 0
        for s in subs:
            if s.assignee_id != m.id:
                continue
            if not s.deadline:
                continue
            try:
                d = datetime.strptime(s.deadline, "%Y-%m-%d").date()
            except ValueError:
                continue
            if d < today:
                overdue += 1
            hours = float(s.estimate_hours or 0)
            total_hours += hours
            for i, (ws, we) in enumerate(zip(week_starts, week_ends)):
                if ws <= d < we:
                    cells[i]["count"] += 1
                    cells[i]["hours"] += hours
                    break
        for c in cells:
            c["hours"] = round(c["hours"], 1)
            c["level"] = ("over" if c["hours"] >= WEEK_HOURS_OVER
                          else "warn" if c["hours"] >= WEEK_HOURS_WARN else "")
        rows.append(dict(
            user=m, cells=cells, total_hours=round(total_hours, 1),
            doing_reqs=owners.get(m.id, 0), overdue=overdue,
        ))

    # 有负载的排前面，其余按工号
    rows.sort(key=lambda r: (-r["total_hours"], r["doing_reqs"], r["user"].id))
    return dict(week_headers=week_headers, rows=rows,
                warn=WEEK_HOURS_WARN, over=WEEK_HOURS_OVER, today=today.isoformat())
