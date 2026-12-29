# -*- coding: utf-8 -*-
from datetime import date

from flask import Blueprint, render_template, request, redirect, url_for, flash, abort
from flask_login import login_required, current_user

from app.utils import role_required, now_str, donut_svg
from app.extensions import db
from app.services import user_service
from app.services import settings_service as ss
from app.services import requirement_repo as rq
from app.services.requirement_repo import STATUS_ORDER
from app.services.dashboard_service import STATUS_COLORS, STATUS_NAMES
from app.services.visibility import _sees_all
from app.models import User, LoginLog, OpLog, Factory, RoleTag, Project, Requirement, Subtask, ProjectMemberRole, ProjectMilestone

bp = Blueprint("admin", __name__, url_prefix="")


@bp.route("/users", methods=["GET", "POST"])
@bp.route("/users/accounts", methods=["GET", "POST"])
@login_required
@role_required("admin", "manager")
def user_accounts():
    if request.method == "POST":
        if current_user.role != "admin":
            abort(403)
        try:
            user_service.create_user(
                request.form.get("username"), request.form.get("password"),
                request.form.get("display_name"), request.form.get("role", "member"),
                request.form.get("job_role", ""),
                request.form.get("factory_id") or None)
            flash("用户已创建")
        except ValueError as e:
            flash(str(e))
        return redirect(url_for("admin.user_accounts"))
    ulist = User.query.order_by(User.id).all()
    factories = Factory.query.order_by(Factory.name).all()
    role_tags = RoleTag.query.order_by(RoleTag.id).all()
    return render_template("users_accounts.html", users=ulist, factories=factories,
                           role_tags=role_tags, can_manage=current_user.role == "admin")


@bp.route("/users/org", methods=["GET"])
@login_required
@role_required("admin", "manager")
def user_org():
    ulist = User.query.order_by(User.id).all()
    factories = Factory.query.order_by(Factory.name).all()
    managers = User.query.filter(User.active == 1).order_by(User.display_name).all()
    return render_template("users_org.html", users=ulist, factories=factories,
                           managers=managers, can_manage=current_user.role == "admin")


@bp.route("/settings", methods=["GET", "POST"])
@login_required
@role_required("admin")
def settings():
    if request.method == "POST":
        ss.set_setting("allow_register", "1" if request.form.get("allow_register") else "0")
        ss.set_setting("register_default_approver", "1" if request.form.get("register_default_approver") else "0")
        ss.set_setting("register_auto_approve", "1" if request.form.get("register_auto_approve") else "0")
        # 消息推送（预留接口，默认关闭）
        ss.set_setting("webhook_enabled", "1" if request.form.get("webhook_enabled") else "0")
        ss.set_setting("webhook_type", request.form.get("webhook_type") or "wecom")
        ss.set_setting("webhook_url", (request.form.get("webhook_url") or "").strip())
        flash("设置已保存")
        return redirect(url_for("admin.settings"))
    return render_template("settings.html",
        allow_register=ss.get_bool("allow_register", True),
        register_default_approver=ss.get_bool("register_default_approver"),
        register_auto_approve=ss.get_bool("register_auto_approve"),
        webhook_enabled=ss.get_bool("webhook_enabled"),
        webhook_type=ss.get_str("webhook_type") or "wecom",
        webhook_url=ss.get_str("webhook_url"))


@bp.route("/admin/seed-demo", methods=["POST"])
@login_required
@role_required("admin")
def seed_demo():
    """一键灌入演示数据（幂等；库内已有较多真实需求时拒绝）。"""
    from app.services import demo_service
    ok, msg = demo_service.seed_demo_data()
    flash(("✅ " if ok else "⚠️ ") + msg)
    return redirect(url_for("requirements.boards") if ok else url_for("admin.settings"))


@bp.route("/factories", methods=["GET", "POST"])
@login_required
@role_required("admin")
def factories():
    if request.method == "POST":
        name = (request.form.get("name") or "").strip()
        code = (request.form.get("code") or "").strip()
        if not name:
            flash("工厂名称不能为空")
        elif Factory.query.filter_by(name=name).first():
            flash("该工厂已存在")
        else:
            db.session.add(Factory(name=name, code=code, created_at=now_str()))
            db.session.commit()
            flash(f"工厂「{name}」已添加")
        return redirect(url_for("admin.factories"))
    flist = Factory.query.order_by(Factory.name).all()
    return render_template("factories.html", factories=flist)


# --------------------------------------------------------------------------- #
# 项目管理（按项目指派多名审批经理）：admin + 审核所有项目的经理可管理；
# 所有经理可见项目目录并可创建项目；成员仅可见自己归属的项目。
# --------------------------------------------------------------------------- #
def _can_manage_projects():
    return (current_user.role == "admin"
            or (current_user.role == "manager" and current_user.reviews_all_projects))


def can_manage_project(user, project):
    """某用户能否管理（改负责经理 / 启停）指定项目。
    admin 恒可；审核所有项目的经理可；被指派为该项目负责经理的经理可。"""
    if user.role == "admin":
        return True
    if user.role == "manager" and user.reviews_all_projects:
        return True
    if user.role == "manager" and user in project.managers:
        return True
    return False


def _can_view_directory(user):
    """项目目录是否对用户可见：经理/管理员恒可见；成员仅在有归属项目时可见。"""
    return user.role in ("admin", "manager")


@bp.route("/projects", methods=["GET", "POST"])
@login_required
def projects():
    if not _can_view_directory(current_user):
        if not current_user.member_projects:
            abort(403)
    if request.method == "POST":
        if current_user.role not in ("admin", "manager"):
            abort(403)
        name = (request.form.get("name") or "").strip()
        if not name:
            flash("项目名称不能为空")
        elif Project.query.filter_by(name=name).first():
            flash("该项目已存在")
        else:
            fid = request.form.get("factory_id") or None
            owner_id = request.form.get("owner_id") or None
            p = Project(
                code=(request.form.get("code") or "").strip() or None,
                name=name,
                description=(request.form.get("description") or "").strip(),
                goal=(request.form.get("goal") or "").strip(),
                owner_id=int(owner_id) if str(owner_id).isdigit() else None,
                phase=request.form.get("phase") or "planning",
                status=request.form.get("status") or "planning",
                priority=request.form.get("priority") or "中",
                start_date=(request.form.get("start_date") or "").strip() or None,
                end_date=(request.form.get("end_date") or "").strip() or None,
                factory_id=int(fid) if str(fid).isdigit() else None,
                active=1, created_at=now_str(),
            )
            db.session.add(p)  # 先入会话，再追加多对多关系，避免 transient 对象 autoflush 告警
            # 指派多名负责审批经理（去重，避免重复条目触发唯一约束）
            seen = set()
            for mid in request.form.getlist("manager_ids"):
                try:
                    mid_i = int(mid)
                    if mid_i in seen:
                        continue
                    seen.add(mid_i)
                    m = db.session.get(User, mid_i)
                    if m and m.role == "manager":
                        p.managers.append(m)
                except ValueError:
                    pass
            # 创建者若是经理，自动成为该项目负责经理，使其可管理自己创建的项目
            if current_user.role == "manager" and current_user.id not in seen:
                p.managers.append(current_user)
            db.session.commit()
            flash(f"项目「{name}」已创建")
        return redirect(url_for("admin.projects"))
    if current_user.role in ("admin", "manager"):
        plist = Project.query.order_by(Project.active.desc(), Project.name).all()
    else:
        plist = list(current_user.member_projects)
    # 搜索 + 状态筛选（服务端）
    q = (request.args.get("q") or "").strip().lower()
    fstatus = request.args.get("status") or ""
    if q:
        plist = [p for p in plist
                 if q in p.name.lower() or q in (p.code or "").lower()
                 or q in (p.goal or "").lower() or q in (p.description or "").lower()]
    if fstatus:
        plist = [p for p in plist if p.status == fstatus]
    # 需求数一次性聚合，避免模板逐行 count() 的 N+1 查询
    from app.models import Requirement
    rows = (db.session.query(Requirement.project_id, db.func.count())
            .filter(Requirement.is_deleted == 0, Requirement.archived == 0,
                    Requirement.project_id.in_([p.id for p in plist] or [0]))
            .group_by(Requirement.project_id).all())
    req_counts = dict(rows)
    managers = User.query.filter_by(role="manager", active=1).order_by(User.display_name).all()
    members = User.query.filter_by(active=1).order_by(User.display_name).all()
    factories = Factory.query.order_by(Factory.name).all()
    can_create = current_user.role in ("admin", "manager")
    return render_template("projects.html", projects=plist, managers=managers,
                           members=members, factories=factories,
                           can_create=can_create, can_manage=_can_manage_projects(),
                           req_counts=req_counts, q=q, fstatus=fstatus)


@bp.route("/projects/<int:pid>", methods=["GET"])
@login_required
def project_detail(pid):
    p = db.get_or_404(Project, pid)
    # 成员仅能看自己归属的项目；经理/管理员恒可见目录并进入
    if current_user.role not in ("admin", "manager") and p not in current_user.member_projects:
        abort(403)
    can_manage = can_manage_project(current_user, p)
    can_view_content = can_manage or (p in current_user.member_projects) or _sees_all(current_user)

    # 维护概览（聚合指标，任何可见者都能看，不含需求明细内容）
    base = Requirement.query.filter(
        Requirement.project_id == pid,
        Requirement.is_deleted != 1,
        Requirement.withdrawn != 1,
        Requirement.archived != 1,
    )
    total = base.count()
    by_status = {s: base.filter_by(status=s).count() for s in STATUS_ORDER}
    today = date.today().isoformat()
    delayed = base.filter(Requirement.status.notin_(["done", "closed", "rejected"]),
                          Requirement.deadline.isnot(None),
                          Requirement.deadline < today).count()
    active_count = by_status.get("in_progress", 0) + by_status.get("testing", 0) + by_status.get("done", 0) + by_status.get("closed", 0)
    rate = round((by_status.get("done", 0) + by_status.get("closed", 0)) * 100 / active_count, 1) if active_count else 0

    subtasks_q = Subtask.query.join(Requirement, Requirement.id == Subtask.req_id).filter(
        Requirement.project_id == pid,
        Requirement.is_deleted != 1,
        Requirement.withdrawn != 1,
        Requirement.archived != 1,
    )
    task_total = subtasks_q.count()
    blocked_tasks = subtasks_q.filter(Subtask.status == "blocked").count()
    testing_tasks = subtasks_q.filter(Subtask.status == "testing").count()
    estimate_hours = sum((s.estimate_hours or 0) for s in subtasks_q.all())
    actual_hours = sum((s.actual_hours or 0) for s in subtasks_q.all())
    acceptance_total = by_status.get("testing", 0) + by_status.get("done", 0) + by_status.get("closed", 0)
    acceptance_pass = by_status.get("done", 0) + by_status.get("closed", 0)
    acceptance_rate = round(acceptance_pass * 100 / acceptance_total, 1) if acceptance_total else 0
    # 健康度分级：逾期/阻塞 ≥3 为风险，1~2 为关注，测试/验收中有任务也为关注
    health, health_class = "健康", "h-good"
    if delayed >= 3 or blocked_tasks >= 3:
        health, health_class = "风险", "h-bad"
    elif delayed >= 1 or blocked_tasks >= 1 or testing_tasks > 0:
        health, health_class = "关注", "h-warn"

    # 需求状态分布环形图（复用全站 SVG 组件）
    status_segments = [{"value": by_status.get(s, 0), "color": STATUS_COLORS[s],
                        "label": STATUS_NAMES[s]} for s in STATUS_ORDER]
    status_donut = donut_svg(status_segments, center_value=str(total), center_label="需求总数")
    status_legend = [(s, STATUS_NAMES[s], STATUS_COLORS[s], by_status.get(s, 0)) for s in STATUS_ORDER]

    # 需求明细仅对有权限者展示（成员/负责经理/审核所有项目者/管理员）
    content_reqs = []
    if can_view_content:
        content_reqs = (rq.active_scope(current_user)
                        .filter(Requirement.project_id == pid)
                        .order_by(Requirement.id.desc()).limit(50).all())

    factories = Factory.query.order_by(Factory.name).all()
    managers = User.query.filter_by(role="manager", active=1).order_by(User.display_name).all()
    members = User.query.filter_by(role="member", active=1).order_by(User.display_name).all()
    member_roles = ProjectMemberRole.query.filter_by(project_id=pid).all()
    milestone_done = sum(1 for m in p.milestones if m.status == "done")
    return render_template("project_detail.html",
                           project=p, total=total, by_status=by_status, delayed=delayed,
                           rate=rate, task_total=task_total, blocked_tasks=blocked_tasks,
                           testing_tasks=testing_tasks, estimate_hours=estimate_hours,
                           actual_hours=actual_hours, acceptance_rate=acceptance_rate,
                           health=health, health_class=health_class,
                           status_donut=status_donut, status_legend=status_legend,
                           content_reqs=content_reqs, can_manage=can_manage,
                           can_view_content=can_view_content, factories=factories,
                           managers=managers, members=members, member_roles=member_roles,
                           milestone_done=milestone_done)


@bp.route("/projects/<int:pid>/managers", methods=["POST"])
@login_required
def project_set_managers(pid):
    p = db.get_or_404(Project, pid)
    if not can_manage_project(current_user, p):
        abort(403)
    p.managers = []
    seen = set()
    for mid in request.form.getlist("manager_ids"):
        try:
            mid_i = int(mid)
            if mid_i in seen:
                continue
            seen.add(mid_i)
            m = db.session.get(User, mid_i)
            if m and m.role == "manager":
                p.managers.append(m)
        except ValueError:
            pass
    db.session.commit()
    flash("已更新项目负责经理")
    return redirect(url_for("admin.project_detail", pid=pid))


@bp.route("/projects/<int:pid>/members", methods=["POST"])
@login_required
def project_set_members(pid):
    p = db.get_or_404(Project, pid)
    if not can_manage_project(current_user, p):
        abort(403)
    p.members = []
    seen = set()
    for uid in request.form.getlist("member_ids"):
        try:
            uid_i = int(uid)
            if uid_i in seen:
                continue
            seen.add(uid_i)
            u = db.session.get(User, uid_i)
            if u and u.role == "member":
                p.members.append(u)
        except ValueError:
            pass
    db.session.commit()
    flash("已更新项目成员")
    return redirect(url_for("admin.project_detail", pid=pid))


@bp.route("/projects/<int:pid>/member_roles", methods=["POST"])
@login_required
def project_set_member_roles(pid):
    p = db.get_or_404(Project, pid)
    if not can_manage_project(current_user, p):
        abort(403)
    uid = request.form.get("user_id")
    role_name = (request.form.get("role_name") or "").strip()
    if not str(uid).isdigit() or not role_name:
        flash("成员职责信息不完整")
        return redirect(url_for("admin.project_detail", pid=pid))
    rec = ProjectMemberRole.query.filter_by(project_id=pid, user_id=int(uid)).first()
    if rec is None:
        rec = ProjectMemberRole(project_id=pid, user_id=int(uid), role_name=role_name)
        db.session.add(rec)
    else:
        rec.role_name = role_name
    db.session.commit()
    flash("已更新成员职责")
    return redirect(url_for("admin.project_detail", pid=pid))


@bp.route("/projects/<int:pid>/milestones", methods=["POST"])
@login_required
def project_add_milestone(pid):
    p = db.get_or_404(Project, pid)
    if not can_manage_project(current_user, p):
        abort(403)
    name = (request.form.get("name") or "").strip()
    if not name:
        flash("里程碑名称不能为空")
        return redirect(url_for("admin.project_detail", pid=pid))
    owner_id = request.form.get("owner_id") or None
    db.session.add(ProjectMilestone(
        project_id=pid,
        name=name,
        description=(request.form.get("description") or "").strip(),
        target_date=(request.form.get("target_date") or "").strip() or None,
        status=request.form.get("status") or "planned",
        owner_id=int(owner_id) if str(owner_id).isdigit() else None,
        created_at=now_str(),
    ))
    db.session.commit()
    flash("已新增里程碑")
    return redirect(url_for("admin.project_detail", pid=pid))


@bp.route("/projects/<int:pid>/toggle", methods=["POST"])
@login_required
def project_toggle(pid):
    p = db.get_or_404(Project, pid)
    if not can_manage_project(current_user, p):
        abort(403)
    p.active = 1 - p.active
    p.status = "paused" if p.active == 0 else (p.status if p.status not in ("paused", "closed") else "active")
    db.session.commit()
    flash("已停用项目" if p.active == 0 else "已启用项目")
    return redirect(url_for("admin.project_detail", pid=pid))


@bp.route("/users/<int:uid>/scope", methods=["POST"])
@login_required
@role_required("admin")
def set_manager_scope_route(uid):
    try:
        user_service.set_manager_scope(uid, request.form.get("manager_scope"), current_user.id)
        flash("已更新经理审核范围")
    except ValueError as e:
        flash(str(e))
    return redirect(url_for("admin.user_accounts"))


@bp.route("/users/<int:uid>/factory", methods=["POST"])
@login_required
@role_required("admin")
def set_factory(uid):
    try:
        user_service.set_factory(uid, request.form.get("factory_id"))
        flash("工厂已更新")
    except ValueError as e:
        flash(str(e))
    return redirect(url_for("admin.user_accounts"))


@bp.route("/users/<int:uid>/seeall", methods=["POST"])
@login_required
@role_required("admin", "manager")
def see_all(uid):
    try:
        u = user_service.toggle_see_all(uid, current_user.id)
        flash("已开启看全部工厂" if u.can_see_all else "已关闭看全部工厂")
    except ValueError as e:
        flash(str(e))
    return redirect(url_for("admin.user_accounts"))


@bp.route("/users/batch_seeall", methods=["POST"])
@login_required
@role_required("admin", "manager")
def batch_see_all():
    uids = request.form.getlist("uids")
    action = request.form.get("action")
    value = 1 if action == "enable" else 0
    try:
        n = user_service.batch_set_see_all(uids, value, current_user.id)
        flash(f"已为 {n} 名成员{'开启' if value else '关闭'}看全部工厂")
    except ValueError as e:
        flash(str(e))
    return redirect(url_for("admin.user_accounts"))


@bp.route("/users/<int:uid>/toggle", methods=["POST"])
@login_required
@role_required("admin")
def toggle(uid):
    try:
        user_service.toggle_active(uid, current_user.id)
    except ValueError as e:
        flash(str(e))
    return redirect(url_for("admin.user_accounts"))


@bp.route("/users/<int:uid>/reset", methods=["POST"])
@login_required
@role_required("admin")
def reset(uid):
    new_pwd = request.form.get("password") or "123456"
    user_service.reset_password(uid, new_pwd)
    flash(f"密码已重置为：{new_pwd}")
    return redirect(url_for("admin.user_accounts"))


@bp.route("/roles", methods=["POST"])
@login_required
@role_required("admin", "manager")
def roles():
    try:
        user_service.add_role_tag(request.form.get("name"))
    except ValueError as e:
        flash(str(e))
    return redirect(request.referrer or url_for("admin.user_accounts"))


@bp.route("/users/<int:uid>/role", methods=["POST"])
@login_required
@role_required("admin")
def change_role_route(uid):
    try:
        user_service.change_role(uid, request.form.get("role"), current_user.id)
        flash("角色已更新")
    except ValueError as e:
        flash(str(e))
    return redirect(url_for("admin.user_accounts"))


@bp.route("/users/<int:uid>/edit", methods=["GET", "POST"])
@login_required
@role_required("admin")
def edit_user(uid):
    user = db.get_or_404(User, uid)
    if request.method == "POST":
        try:
            user_service.update_user(
                uid,
                request.form.get("display_name"),
                request.form.get("job_role"),
                request.form.get("dept_name"),
                request.form.get("title"),
                request.form.get("manager_user_id"),
                request.form.get("employment_status") or "active",
                request.form.get("data_scope") or "factory",
                request.form.get("factory_id") or None,
                request.form.get("manager_scope") or None,
            )
            flash("用户信息已更新")
        except ValueError as e:
            flash(str(e))
        return redirect(url_for("admin.user_org"))
    factories = Factory.query.order_by(Factory.name).all()
    managers = User.query.filter(User.active == 1).order_by(User.display_name).all()
    return render_template("user_edit.html", u=user, factories=factories, managers=managers)


@bp.route("/roles/<int:tid>/delete", methods=["POST"])
@login_required
@role_required("admin", "manager")
def delete_role_tag_route(tid):
    try:
        user_service.delete_role_tag(tid)
        flash("标签已删除")
    except ValueError as e:
        flash(str(e))
    return redirect(url_for("admin.user_accounts"))


@bp.route("/logs")
@login_required
@role_required("manager", "admin")
def logs():
    login_rows, op_rows = [], []
    for lg in LoginLog.query.order_by(LoginLog.id.desc()).limit(200).all():
        u = db.session.get(User, lg.user_id)
        login_rows.append({"login_time": lg.login_time, "logout_time": lg.logout_time,
                           "ip": lg.ip, "user_agent": lg.user_agent,
                           "name": u.display_name if u else "?", "username": u.username if u else "?"})
    for o in OpLog.query.order_by(OpLog.id.desc()).limit(200).all():
        u = db.session.get(User, o.user_id) if o.user_id else None
        op_rows.append({"created_at": o.created_at, "action": o.action, "detail": o.detail,
                        "ip": o.ip, "name": u.display_name if u else "系统"})
    return render_template("logs.html", login_rows=login_rows, op_rows=op_rows)
