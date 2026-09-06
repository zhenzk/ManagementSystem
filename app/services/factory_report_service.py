# -*- coding: utf-8 -*-
"""工厂维度报表：按可见性聚合各工厂的需求概况（纯内网、无外部依赖）。

- 事业部角色(admin/manager) 或 被开启 can_see_all 的成员：看全部工厂
- 普通成员：只看本工厂
所有数据复用 requirement_repo 的可见性规则（此处直接用 visible_factory_ids 过滤工厂集合，
再对每个工厂做已过滤的计数；软删/撤回需求不计入）。
"""
from datetime import date, timedelta

from app.extensions import db
from app.models import Requirement, Factory
from app.services.visibility import visible_factory_ids
from app.services.dashboard_service import STATUS_ORDER
from app.utils import hbar_svg


def factory_report(user):
    fids = visible_factory_ids(user)
    if fids is None:
        factories = Factory.query.order_by(Factory.id).all()
    elif None in fids:
        # 未分配工厂的成员：无可见工厂集合
        factories = []
    else:
        factories = Factory.query.filter(Factory.id.in_(fids)).order_by(Factory.id).all()
    fac_ids = [f.id for f in factories]

    today = date.today().isoformat()
    mon = (date.today() - timedelta(days=date.today().weekday())).isoformat()

    # 一次性分组聚合，替代「每工厂约 9 次 count」的 N+1（工厂多时尤为明显）
    if fac_ids:
        visible = (
            db.session.query(Requirement.factory_id, Requirement.status, db.func.count())
            .filter(Requirement.factory_id.in_(fac_ids),
                    Requirement.is_deleted == 0, Requirement.withdrawn == 0)
            .group_by(Requirement.factory_id, Requirement.status).all()
        )
        status_map = {}
        for fid, st, cnt in visible:
            status_map.setdefault(fid, {})[st] = cnt

        overdue_map = dict(
            db.session.query(Requirement.factory_id, db.func.count())
            .filter(Requirement.factory_id.in_(fac_ids),
                    Requirement.is_deleted == 0, Requirement.withdrawn == 0,
                    Requirement.status.notin_(["done", "closed", "rejected"]),
                    Requirement.deadline.isnot(None),
                    Requirement.deadline < today)
            .group_by(Requirement.factory_id).all()
        )
        new_map = dict(
            db.session.query(Requirement.factory_id, db.func.count())
            .filter(Requirement.factory_id.in_(fac_ids),
                    Requirement.is_deleted == 0, Requirement.withdrawn == 0,
                    Requirement.created_at >= mon)
            .group_by(Requirement.factory_id).all()
        )
        done_map = dict(
            db.session.query(Requirement.factory_id, db.func.count())
            .filter(Requirement.factory_id.in_(fac_ids),
                    Requirement.is_deleted == 0, Requirement.withdrawn == 0,
                    Requirement.completed_at >= mon)
            .group_by(Requirement.factory_id).all()
        )

        rows = []
        for f in factories:
            by_status = {s: status_map.get(f.id, {}).get(s, 0) for s in STATUS_ORDER}
            active = by_status["in_progress"] + by_status["testing"] + by_status["done"] + by_status["closed"]
            rate = round((by_status["done"] + by_status["closed"]) * 100 / active, 1) if active else 0
            rows.append(dict(
                factory=f, total=sum(by_status.values()), by_status=by_status, rate=rate,
                overdue=overdue_map.get(f.id, 0),
                new_week=new_map.get(f.id, 0), done_week=done_map.get(f.id, 0),
            ))
    else:
        rows = []

    # 工厂间需求总量对比（横向柱状图）
    compare = ""
    if rows:
        compare = hbar_svg([
            {"label": r["factory"].name, "value": r["total"], "color": "#206bc4"}
            for r in rows
        ])

    grand_total = sum(r["total"] for r in rows)
    grand_overdue = sum(r["overdue"] for r in rows)
    grand_done = sum(r["by_status"]["done"] + r["by_status"].get("closed", 0) for r in rows)
    grand_active = sum(r["by_status"]["in_progress"] + r["by_status"].get("testing", 0) + r["by_status"]["done"] + r["by_status"].get("closed", 0) for r in rows)
    grand_rate = round(grand_done * 100 / grand_active, 1) if grand_active else 0

    return dict(rows=rows, compare=compare, factories=factories,
                grand_total=grand_total, grand_overdue=grand_overdue, grand_rate=grand_rate)
