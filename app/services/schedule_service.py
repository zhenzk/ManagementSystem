# -*- coding: utf-8 -*-
"""排期总览板（甘特式周窗口）的数据层。

回答经理两个问题：
1. 「已排期的需求都落在哪几周」——时间条落在周窗口上；
2. 「哪些需求还悬着没排」——待排期队列（已通过/已排期/进行中但无计划日期）。

可见性与看板一致：按查看者的工厂/数据范围收窄；仅统计未完结需求。
"""
from datetime import date, datetime, timedelta

from app.models import Requirement
from app.services.visibility import visible_factory_ids

DEFAULT_WEEKS = 8
BAR_COLORS = {           # 与看板优先级色一致
    "高": "#ef4444", "中": "#3b82f6", "低": "#94a3b8",
}


def _monday(day):
    return day - timedelta(days=day.weekday())


def _parse_d(v):
    try:
        return datetime.strptime(v, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


def schedule_data(user, weeks=DEFAULT_WEEKS):
    """返回 {week_headers, scheduled, unscheduled, window}。

    scheduled 项含条形定位信息：left/width 为相对窗口的百分比（越界自动裁剪并打标）。
    """
    today = date.today()
    w0 = _monday(today)
    window_end = w0 + timedelta(weeks=weeks)

    q = Requirement.query.filter(
        Requirement.is_deleted != 1, Requirement.withdrawn != 1,
        Requirement.archived != 1,
        Requirement.status.in_(["approved", "planned", "in_progress", "testing"]))
    fids = visible_factory_ids(user)
    if fids is not None:
        q = q.filter(Requirement.factory_id.in_(fids))
    reqs = q.order_by(Requirement.id.desc()).all()
    # 未排期的排后面：有计划结束日的在前（按结束日升序），仅有 deadline 的次之
    def _sort_key(it):
        r = it["r"]
        pe = _parse_d(r.planned_end) or _parse_d(r.planned_start)
        dl = _parse_d(r.deadline)
        return (0, pe.toordinal()) if pe else ((1, dl.toordinal()) if dl else (2, r.id * -1))

    week_headers = [dict(label=f"{(w0 + timedelta(weeks=i)).month}/{(w0 + timedelta(weeks=i)).day}",
                         start=(w0 + timedelta(weeks=i)).isoformat())
                    for i in range(weeks)]

    scheduled, unscheduled = [], []
    for r in reqs:
        ps, pe = _parse_d(r.planned_start), _parse_d(r.planned_end)
        item = dict(r=r, req_no=r.req_no or f"#{r.id}", priority=r.priority,
                    color=BAR_COLORS.get(r.priority, "#94a3b8"),
                    status=r.status, owner=_owner_name(r),
                    overdue=bool(r.deadline and r.deadline < today.isoformat()
                                 and r.status not in ("done", "closed")))
        if ps is None and pe is None:
            unscheduled.append(item)
            continue
        # 计划区间与窗口求交；只展示与窗口相交或窗口结束后才开始之前的活跃排期
        lo = ps or pe
        hi = pe or ps
        if hi < w0 or lo >= window_end:
            item.update(clipped="out", left=0, width=100)
            scheduled.append(item)
            continue
        left_days = max((lo - w0).days, 0)
        right_days = min(((hi - w0).days + 1), weeks * 7)   # 含结束日当天
        span = max(right_days - left_days, 1)
        item.update(
            left=round(left_days / (weeks * 7) * 100, 2),
            width=round(span / (weeks * 7) * 100, 2),
            clipped="start" if (ps and ps < w0) else ("end" if (hi >= window_end) else ""),
            range_text=f"{(ps or pe).isoformat()} ~ {(pe or ps).isoformat()}",
        )
        scheduled.append(item)

    return dict(week_headers=week_headers, scheduled=sorted(scheduled, key=_sort_key),
                unscheduled=unscheduled,
                window=dict(start=w0.isoformat(), end=(window_end - timedelta(days=1)).isoformat()),
                today=today.isoformat(), weeks=weeks)


def _owner_name(r):
    if r.assignee:
        return r.assignee.display_name
    leader = next((c for c in r.claims if c.is_leader), None)
    return leader.user.display_name if leader and leader.user else "—"
