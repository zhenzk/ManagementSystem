# -*- coding: utf-8 -*-
"""BI 大屏数据聚合：在仪表盘/工厂报表基础上，为全屏看板准备大图数据。

纯 ORM + 服务端 SVG，零外部依赖、离线可用。所有查询遵循 requirement_repo 的可见性作用域。
"""
from app.services.dashboard_service import (
    dashboard_data, STATUS_ORDER, STATUS_NAMES, STATUS_COLORS,
    PRIORITY_ORDER, PRIORITY_COLORS,
)
from app.services.factory_report_service import factory_report
from app.services import requirement_repo as rq
from app.models import Requirement
from app.utils import donut_svg, hbar_svg

CATEGORIES = ["通用", "设备", "工艺", "质量", "IT系统", "安全", "物料", "其他"]


def bi_data(user):
    d = dashboard_data(user)
    fr = factory_report(user)
    base = rq.active_scope(user)

    # 分类分布
    by_cat = {c: base.filter_by(category=c).count() for c in CATEGORIES}
    cat_segments = [{"value": by_cat[c], "color": "#0ea5e9", "label": c}
                    for c in CATEGORIES if by_cat[c]]
    cat_bars = hbar_svg(cat_segments) if cat_segments else ""

    # 优先级环形图
    prio_segments = [{"value": d["by_priority"][p], "color": PRIORITY_COLORS[p], "label": p}
                     for p in PRIORITY_ORDER if d["by_priority"][p]]
    prio_donut = donut_svg(
        prio_segments,
        center_value=sum(d["by_priority"].values()),
        center_label="优先级",
    ) if prio_segments else ""

    return dict(
        d=d, fr=fr, cat_bars=cat_bars, prio_donut=prio_donut,
        status_order=STATUS_ORDER, status_names=STATUS_NAMES, status_colors=STATUS_COLORS,
        priority_order=PRIORITY_ORDER, priority_colors=PRIORITY_COLORS,
        categories=CATEGORIES, by_cat=by_cat,
    )
