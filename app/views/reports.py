# -*- coding: utf-8 -*-
from datetime import date, datetime

from flask import Blueprint, request, redirect, url_for, render_template
from flask_login import login_required, current_user

from app.services import report_service
from app.services import workload_service
from app.services import schedule_service
from app.services.dashboard_service import STATUS_ORDER, STATUS_COLORS, STATUS_NAMES
from app.services import requirement_repo as rq
from app.models import User, Requirement
from app.extensions import db
from app.utils import donut_svg, hbar_svg

bp = Blueprint("reports", __name__, url_prefix="")


def _int_arg(name, default, lo, hi):
    """Numeric query arg with fallback: ?weeks=abc must not 500 the page."""
    try:
        value = int(request.args.get(name) or default)
    except (TypeError, ValueError):
        value = default
    return min(max(value, lo), hi)


def _day_arg():
    """Report day query arg; a malformed date falls back to today."""
    day = request.args.get("day") or date.today().isoformat()
    try:
        datetime.strptime(day, "%Y-%m-%d")
    except (TypeError, ValueError):
        return date.today().isoformat()
    return day


def _person_id_arg():
    """person filter: members only see themselves; a non-numeric value
    from a manager/admin means "everyone" instead of a 500."""
    if current_user.role == "member":
        return current_user.id
    person = request.args.get("person", "")
    try:
        return int(person) if person else None
    except (TypeError, ValueError):
        return None


@bp.route("/workload")
@login_required
def workload():
    """人员负载视图：成员 × 未来 4 周的任务量与工时矩阵（排期看板）。"""
    weeks = _int_arg("weeks", 4, 2, 8)
    data = workload_service.workload_data(current_user, weeks=weeks)
    return render_template("workload.html", **data)


@bp.route("/schedule")
@login_required
def schedule_board():
    """排期总览板：已排期需求的周窗口时间条 + 待排期队列（经理就地设日期）。"""
    weeks = _int_arg("weeks", 8, 4, 12)
    data = schedule_service.schedule_data(current_user, weeks=weeks)
    data["can_schedule"] = current_user.role in ("manager", "admin")
    return render_template("schedule.html", **data)


@bp.route("/reports")
@login_required
def view():
    kind = request.args.get("kind", "daily")
    day = _day_arg()
    person = request.args.get("person", "")
    person_id = _person_id_arg()

    data = report_service.report_data(kind, day, person_id, current_user)
    members = [] if current_user.role == "member" else \
        User.query.filter_by(active=1).order_by(User.id).all()

    # 状态分布环形图（按可见性作用域，且排除软删/撤回）
    req_base = rq.active_scope(current_user)
    base_ids = req_base.with_entities(Requirement.id)
    status_counts = dict(
        db.session.query(Requirement.status, db.func.count())
        .filter(Requirement.id.in_(base_ids)).group_by(Requirement.status).all()
    )
    by_status = {s: status_counts.get(s, 0) for s in STATUS_ORDER}
    status_donut = donut_svg(
        [{"value": by_status[s], "color": STATUS_COLORS[s], "label": STATUS_NAMES[s]} for s in STATUS_ORDER],
        center_value=sum(by_status.values()), center_label="需求总数")
    status_legend = [(s, STATUS_NAMES[s], STATUS_COLORS[s], by_status[s]) for s in STATUS_ORDER]

    # 人员工作量柱状图（仅管理员/经理查看全员时）
    workload_bars = ""
    if current_user.role != "member" and not person:
        workload_bars = hbar_svg([
            {"label": u["display_name"], "value": u["done_cnt"], "color": "#10b981"} for u in data["workload"]
        ]) if data["workload"] else ""

    return render_template("reports.html", kind=kind, day=day, person=person,
                           sd=data["start"], ed=data["end"], members=members,
                           status_donut=status_donut, status_legend=status_legend,
                           workload_bars=workload_bars, **data)


@bp.route("/reports/export")
@login_required
def export():
    kind = request.args.get("kind", "daily")
    day = _day_arg()
    person = request.args.get("person", "")
    person_id = _person_id_arg()
    fmt = request.args.get("fmt", "csv")
    if fmt == "xlsx":
        return report_service.export_xlsx(kind, day, person_id, current_user.role, current_user)
    return report_service.export_csv(kind, day, person_id, current_user.role, current_user)


@bp.route("/reports/factory")
@login_required
def factory_view():
    """工厂维度报表：按可见性聚合各工厂需求概况。"""
    from app.services.factory_report_service import factory_report
    data = factory_report(current_user)
    return render_template(
        "reports_factory.html",
        rows=data["rows"], compare=data["compare"],
        grand_total=data["grand_total"], grand_overdue=data["grand_overdue"],
        grand_rate=data["grand_rate"],
        status_order=STATUS_ORDER, status_names=STATUS_NAMES, status_colors=STATUS_COLORS,
    )
