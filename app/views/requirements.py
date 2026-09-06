# -*- coding: utf-8 -*-
import os
from datetime import date

from flask import Blueprint, render_template, request, redirect, url_for, flash, abort, send_file
from flask_login import login_required, current_user

from app.services import requirement_service as rs
from app.services import dashboard_service
from app.services import requirement_repo as rq
from app.services import comment_service as cs
from app.services import attachment_service as atts
from app.services import template_service as ts
from app.services import reminder_service as rms
from app.services.visibility import visible_factory_ids
from app.extensions import db
from app.models import Requirement, Claim, Subtask, User, Factory, RoleTag, Comment, Attachment, Project
from app.utils import role_required

bp = Blueprint("requirements", __name__, url_prefix="")


@bp.route("/")
@login_required
def dashboard():
    data = dashboard_service.dashboard_data(current_user)
    return render_template("dashboard.html", **data)


@bp.route("/boards")
@login_required
def boards():
    show_archived = request.args.get("archived") == "1"
    filters = {
        "q": request.args.get("q", "").strip(),
        "status": request.args.get("status", "").strip(),
        "priority": request.args.get("priority", "").strip(),
        "category": request.args.get("category", "").strip(),
        "project_id": request.args.get("project_id", "").strip(),
        "factory_id": request.args.get("factory_id", "").strip(),
        "assignee_id": request.args.get("assignee_id", "").strip(),
        "date_from": request.args.get("date_from", "").strip(),
        "date_to": request.args.get("date_to", "").strip(),
        "include_archived": show_archived,
    }
    lists = rq.boards_lists(current_user, filters)
    today = date.today().isoformat()

    # 工厂下拉（仅事业部角色需要）；负责人下拉（可见范围内成员）
    factories = []
    if visible_factory_ids(current_user) is None:
        from app.models import Factory
        factories = Factory.query.order_by(Factory.name).all()
    fids = visible_factory_ids(current_user)
    members_q = User.query.filter_by(active=1)
    if fids is not None:
        members_q = members_q.filter(User.factory_id.in_(fids))
    members = members_q.order_by(User.display_name).all()
    # 项目下拉：启用中的项目
    projects = Project.query.filter_by(active=1).order_by(Project.name).all()

    return render_template("boards.html", today=today, factories=factories,
                           members=members, projects=projects, filters=filters,
                           show_archived=show_archived, **lists)


@bp.route("/req/new", methods=["GET", "POST"])
@login_required
def new():
    if request.method == "POST":
        try:
            rs.create_requirement(current_user, request.form)
            flash("需求已提交，等待经理审核")
        except rs.RequirementError as e:
            flash(e.message)
        return redirect(url_for("requirements.boards"))
    # 模板预填：/req/new?tpl=<id>
    prefill = None
    tpl_id = request.args.get("tpl")
    if tpl_id:
        try:
            prefill = ts.to_form_fields(ts.get_template(int(tpl_id)))
        except Exception:
            prefill = None
    templates = ts.list_templates()
    projects = Project.query.filter_by(active=1).order_by(Project.name).all()
    return render_template("req_form.html", req=None, prefill=prefill,
                           templates=templates, projects=projects)


@bp.route("/req/<int:rid>/edit", methods=["GET", "POST"])
@login_required
def edit(rid):
    r = rq.get_visible_or_404(rid, current_user)
    if r.status != "rejected" or r.submitter_id != current_user.id:
        abort(403)
    if request.method == "POST":
        try:
            rs.resubmit(r, current_user, request.form)
            flash("已重新提报，等待审核")
        except rs.RequirementError as e:
            flash(e.message)
        return redirect(url_for("requirements.detail", rid=rid))
    projs = Project.query.filter_by(active=1).order_by(Project.name).all()
    # 编辑时若当前项目已停用，仍保留选项以免丢失预选
    if r.project_id and r.project and not r.project.is_active:
        projs = projs + [r.project]
    return render_template("req_form.html", req=r, templates=ts.list_templates(), projects=projs)


@bp.route("/m/new", methods=["GET", "POST"])
@login_required
def new_mobile():
    """移动端现场快速提报：精简字段、大控件、分类优先。"""
    if request.method == "POST":
        try:
            rs.create_requirement(current_user, request.form)
            flash("需求已提交，等待经理审核")
        except rs.RequirementError as e:
            flash(e.message)
        return redirect(url_for("requirements.boards"))
    prefill = None
    tpl_id = request.args.get("tpl")
    if tpl_id:
        try:
            prefill = ts.to_form_fields(ts.get_template(int(tpl_id)))
        except Exception:
            prefill = None
    templates = ts.list_templates()
    projects = Project.query.filter_by(active=1).order_by(Project.name).all()
    return render_template("req_form_mobile.html", prefill=prefill,
                           templates=templates, projects=projects)


@bp.route("/m/approve")
@login_required
@role_required("manager", "admin")
def approve_mobile():
    """移动端经理审批：待审核需求大卡片列表，一键通过/驳回（车间/外勤场景）。"""
    from app.services.visibility import visible_factory_ids
    q = rq.active_scope(current_user).filter(Requirement.status == "pending")
    fids = visible_factory_ids(current_user)
    if fids is not None:
        q = q.filter(Requirement.factory_id.in_(fids))
    pending = q.order_by(Requirement.created_at.asc()).limit(50).all()
    return render_template("approve_mobile.html", pending=pending)


@bp.route("/m/boards")
@login_required
def boards_mobile():
    """移动端看板列表：与我相关（提交/认领/被指派）的未完结需求。"""
    from app.services.visibility import visible_factory_ids
    from sqlalchemy import or_
    q = rq.active_scope(current_user).filter(
        Requirement.status.notin_(["done", "closed", "rejected"]),
        or_(Requirement.submitter_id == current_user.id,
            Requirement.assignee_id == current_user.id,
            Requirement.claims.any(Claim.user_id == current_user.id)))
    fids = visible_factory_ids(current_user)
    if fids is not None:
        q = q.filter(Requirement.factory_id.in_(fids))
    mine = q.order_by(Requirement.id.desc()).limit(50).all()
    return render_template("boards_mobile.html", mine=mine, today=date.today().isoformat())


# --------------------------------------------------------------------------- #
# Excel 批量导入（经理/管理员）：存量表格迁移的最低成本通道
# --------------------------------------------------------------------------- #
@bp.route("/req/import", methods=["GET", "POST"])
@login_required
@role_required("manager", "admin")
def import_reqs():
    from app.services import import_service as imp
    result = None
    if request.method == "POST":
        file = request.files.get("file")
        if not file or not file.filename:
            flash("请选择要导入的 xlsx 文件")
        elif not file.filename.lower().endswith((".xlsx",)):
            flash("仅支持 .xlsx 格式（可用下方模板填写）")
        else:
            try:
                items = imp.parse_workbook(file)
            except ValueError as e:
                flash(str(e))
            except Exception:
                flash("文件解析失败，请确认是有效的 xlsx 文件")
            else:
                created, errors, _ = imp.import_requirements(current_user, items)
                result = dict(created=created, errors=errors, total=len(items))
                if created:
                    audit = f"批量导入需求 {created} 条"
                    from app.utils import audit as _audit
                    _audit(current_user, "导入需求", audit)
    return render_template("req_import.html", result=result)


@bp.route("/req/import/template")
@login_required
@role_required("manager", "admin")
def import_template():
    from app.services import import_service as imp
    from flask import send_file
    buf = imp.generate_template()
    return send_file(buf, as_attachment=True, download_name="需求导入模板.xlsx",
                     mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


# --------------------------------------------------------------------------- #
# 需求模板（manager/admin 可管理，全员可预填）
# --------------------------------------------------------------------------- #
@bp.route("/templates")
@login_required
def templates():
    items = ts.list_templates()
    can_manage = current_user.role in ("manager", "admin")
    return render_template("templates.html", templates=items, can_manage=can_manage)


@bp.route("/templates/new", methods=["GET", "POST"])
@login_required
def template_new():
    if current_user.role not in ("manager", "admin"):
        abort(403)
    if request.method == "POST":
        try:
            ts.create_template(current_user, request.form)
            flash("模板已创建")
        except ts.TemplateError as e:
            flash(e.message)
        return redirect(url_for("requirements.templates"))
    return render_template("template_form.html", t=None)


@bp.route("/templates/<int:tid>/edit", methods=["GET", "POST"])
@login_required
def template_edit(tid):
    if current_user.role not in ("manager", "admin"):
        abort(403)
    t = ts.get_template(tid)
    if request.method == "POST":
        try:
            ts.update_template(tid, current_user, request.form)
            flash("模板已保存")
        except ts.TemplateError as e:
            flash(e.message)
        return redirect(url_for("requirements.templates"))
    return render_template("template_form.html", t=t)


@bp.route("/templates/<int:tid>/delete", methods=["POST"])
@login_required
def template_delete(tid):
    if current_user.role not in ("manager", "admin"):
        abort(403)
    try:
        ts.delete_template(tid, current_user)
        flash("模板已删除")
    except ts.TemplateError as e:
        flash(e.message)
    return redirect(url_for("requirements.templates"))


@bp.route("/req/<int:rid>")
@login_required
def detail(rid):
    r = rq.get_visible_or_404(rid, current_user)
    claims = sorted(r.claims, key=lambda c: (not c.is_leader, c.claimed_at))
    subtasks = sorted(r.subtasks, key=lambda s: s.id)
    my_claim = next((c for c in r.claims if c.user_id == current_user.id), None)
    leader = next((c for c in r.claims if c.is_leader), None)
    fids = visible_factory_ids(current_user)
    members_q = User.query.filter_by(active=1)
    if fids is not None:
        members_q = members_q.filter(User.factory_id.in_(fids))
    members = members_q.order_by(User.id).all()
    role_tags = [t.name for t in RoleTag.query.order_by(RoleTag.id).all()]
    is_leader = bool(leader and leader.user_id == current_user.id)
    can_review = rs.can_review_requirement(current_user, r) and r.status == "pending" and r.withdrawn != 1
    can_plan = current_user.role in ("manager", "admin") and r.status == "approved"
    # 指派/转移/排期：经理调度三件套（指派含改派，故 in_progress 也可操作）
    can_assign = (current_user.role in ("manager", "admin")
                  and r.status in ("approved", "planned", "in_progress"))
    can_transfer = (current_user.role in ("manager", "admin")
                    and r.status in ("approved", "planned", "in_progress", "testing"))
    can_schedule = current_user.role in ("manager", "admin") and r.status != "closed"
    can_finish = (is_leader or current_user.role in ("manager", "admin")) and r.status == "in_progress"
    # 验收/打回/关闭：自提自领的提交人不可自验收，按钮显隐与服务端校验共用同一规则
    can_accept = rs.can_accept_requirement(r, current_user)
    can_reopen = can_accept
    can_close = rs.can_close_requirement(r, current_user)
    can_withdraw = (r.submitter_id == current_user.id and r.status == "pending" and r.withdrawn != 1)
    can_delete = ((r.submitter_id == current_user.id and r.status in ("pending", "rejected"))
                  or current_user.role in ("manager", "admin"))
    can_archive = current_user.role in ("manager", "admin")
    # 指派审批经理（按项目）：pending 且非本人可审时，提示待谁审核
    project_managers = list(r.project.managers) if r.project else []
    comments = Comment.query.filter_by(req_id=r.id, parent_id=None).order_by(Comment.id.asc()).all()
    attachments = Attachment.query.filter_by(req_id=r.id).order_by(Attachment.id.desc()).all()
    for a in attachments:
        a.human = atts.human_size(a.size)
    # 变更记录：取与本需求相关的最近操作日志（按 #id / 业务编号双模式匹配，精确边界）
    history = _req_history(r)
    return render_template("req_detail.html", r=r, claims=claims, subtasks=subtasks,
                           my_claim=my_claim, leader=leader, is_leader=is_leader,
                           members=members, role_tags=role_tags,
                           can_review=can_review, can_plan=can_plan, can_finish=can_finish,
                           can_accept=can_accept, can_reopen=can_reopen, can_close=can_close,
                           can_withdraw=can_withdraw, can_delete=can_delete,
                           can_archive=can_archive,
                           can_assign=can_assign, can_transfer=can_transfer,
                           can_schedule=can_schedule,
                           project_managers=project_managers,
                           comments=comments, attachments=attachments, history=history)


def _req_history(r, limit=15):
    """从操作日志中提取与本需求相关的最近变更（含指派/转移/排期/审核等）。"""
    import re as _re
    from app.models import OpLog, User
    like = f"%#{r.id}%"
    rows = list(OpLog.query.filter(OpLog.detail.like(like))
                .order_by(OpLog.id.desc()).limit(60).all())
    if r.req_no:
        rows += list(OpLog.query.filter(OpLog.detail.like(f"%{r.req_no}%"))
                     .order_by(OpLog.id.desc()).limit(30).all())
    rx = _re.compile(rf"#{r.id}(?!\d)")
    if r.req_no:
        rx = _re.compile(rf"#{r.id}(?!\d)|{_re.escape(r.req_no)}")
    seen, items = set(), []
    for h in sorted(rows, key=lambda x: x.id, reverse=True):
        if h.id in seen:
            continue
        seen.add(h.id)
        if rx.search(h.detail or ""):
            items.append(h)
        if len(items) >= limit:
            break
    if items:
        names = {u.id: u.display_name for u in
                 User.query.filter(User.id.in_([h.user_id for h in items])).all()}
        for h in items:
            h.actor_name = names.get(h.user_id, "?")
    return items


@bp.route("/req/<int:rid>/archive", methods=["POST"])
@login_required
def archive(rid):
    if current_user.role not in ("admin", "manager"):
        abort(403)
    r = rq.get_visible_or_404(rid, current_user)
    r.archived = 1
    db.session.commit()
    flash("需求已归档（不再出现在看板/报表，可在「查看已归档」中恢复）")
    return redirect(url_for("requirements.detail", rid=rid))


@bp.route("/req/<int:rid>/unarchive", methods=["POST"])
@login_required
def unarchive(rid):
    if current_user.role not in ("admin", "manager"):
        abort(403)
    r = rq.get_visible_or_404(rid, current_user)
    r.archived = 0
    db.session.commit()
    flash("需求已取消归档")
    return redirect(url_for("requirements.detail", rid=rid))


@bp.route("/req/<int:rid>/review", methods=["POST"])
@login_required
def review(rid):
    r = rq.get_visible_or_404(rid, current_user)
    try:
        flash(rs.review(r, current_user, request.form.get("action"),
                        request.form.get("reason")))
    except rs.RequirementError as e:
        flash(e.message)
    return redirect(url_for("requirements.detail", rid=rid))


@bp.route("/req/<int:rid>/plan", methods=["POST"])
@login_required
def plan(rid):
    r = rq.get_visible_or_404(rid, current_user)
    try:
        flash(rs.plan(r, current_user))
    except rs.RequirementError as e:
        flash(e.message)
    return redirect(url_for("requirements.detail", rid=rid))


@bp.route("/req/<int:rid>/assign", methods=["POST"])
@login_required
def assign(rid):
    r = rq.get_visible_or_404(rid, current_user)
    try:
        flash(rs.assign(r, current_user, request.form.get("assignee_id"),
                        request.form.get("note", "")))
    except rs.RequirementError as e:
        flash(e.message)
    return redirect(url_for("requirements.detail", rid=rid))


@bp.route("/req/<int:rid>/transfer_leader", methods=["POST"])
@login_required
def transfer_leader(rid):
    r = rq.get_visible_or_404(rid, current_user)
    try:
        flash(rs.transfer_leader(r, current_user, request.form.get("new_leader_id"),
                                 request.form.get("note", "")))
    except rs.RequirementError as e:
        flash(e.message)
    return redirect(url_for("requirements.detail", rid=rid))


@bp.route("/req/<int:rid>/schedule", methods=["POST"])
@login_required
def schedule(rid):
    r = rq.get_visible_or_404(rid, current_user)
    try:
        flash(rs.update_schedule(r, current_user,
                                 request.form.get("planned_start") or None,
                                 request.form.get("planned_end") or None,
                                 request.form.get("note", "")))
    except rs.RequirementError as e:
        flash(e.message)
    # 排期板上就地设置日期后回跳排期板，其余场景回详情页
    next_url = request.form.get("next")
    if next_url and next_url.startswith("/"):
        return redirect(next_url)
    return redirect(url_for("requirements.detail", rid=rid))


@bp.route("/req/<int:rid>/finish", methods=["POST"])
@login_required
def finish(rid):
    r = rq.get_visible_or_404(rid, current_user)
    try:
        flash(rs.finish(r, current_user))
    except rs.RequirementError as e:
        flash(e.message)
    return redirect(url_for("requirements.detail", rid=rid))


@bp.route("/req/<int:rid>/accept", methods=["POST"])
@login_required
def accept(rid):
    r = rq.get_visible_or_404(rid, current_user)
    try:
        flash(rs.accept(r, current_user, request.form.get("acceptance_note", "")))
    except rs.RequirementError as e:
        flash(e.message)
    return redirect(url_for("requirements.detail", rid=rid))


@bp.route("/req/<int:rid>/reopen", methods=["POST"])
@login_required
def reopen(rid):
    r = rq.get_visible_or_404(rid, current_user)
    try:
        flash(rs.reopen(r, current_user, request.form.get("acceptance_note", "")))
    except rs.RequirementError as e:
        flash(e.message)
    return redirect(url_for("requirements.detail", rid=rid))


@bp.route("/req/<int:rid>/close", methods=["POST"])
@login_required
def close(rid):
    r = rq.get_visible_or_404(rid, current_user)
    try:
        flash(rs.close(r, current_user,
                       request.form.get("close_note", ""),
                       request.form.get("retrospective", "")))
    except rs.RequirementError as e:
        flash(e.message)
    return redirect(url_for("requirements.detail", rid=rid))


@bp.route("/req/<int:rid>/comment", methods=["POST"])
@login_required
def add_comment(rid):
    r = rq.get_visible_or_404(rid, current_user)
    try:
        cs.add_comment(r, current_user, request.form.get("content"),
                       request.form.get("parent_id"))
        flash("评论已发布")
    except ValueError as e:
        flash(str(e))
    return redirect(url_for("requirements.detail", rid=rid) + "#comments")


@bp.route("/req/<int:rid>/comment/<int:cid>/delete", methods=["POST"])
@login_required
def delete_comment(rid, cid):
    rq.get_visible_or_404(rid, current_user)
    try:
        cs.delete_comment(cid, current_user)
        flash("评论已删除")
    except ValueError as e:
        flash(str(e))
    return redirect(url_for("requirements.detail", rid=rid) + "#comments")


@bp.route("/req/<int:rid>/attachment", methods=["POST"])
@login_required
def upload_attachment(rid):
    r = rq.get_visible_or_404(rid, current_user)
    try:
        atts.save_attachment(r, current_user, request.files.get("file"))
        flash("附件已上传")
    except ValueError as e:
        flash(str(e))
    return redirect(url_for("requirements.detail", rid=rid) + "#attachments")


@bp.route("/attachment/<int:aid>/download")
@login_required
def download_attachment(aid):
    att = Attachment.query.get_or_404(aid)
    rq.get_visible_or_404(att.req_id, current_user)
    path = os.path.join(atts.UPLOAD_DIR, att.saved_name)
    if not os.path.exists(path):
        abort(404)
    return send_file(path, as_attachment=True, download_name=att.filename)


@bp.route("/attachment/<int:aid>/delete", methods=["POST"])
@login_required
def delete_attachment(aid):
    att = Attachment.query.get_or_404(aid)
    rid = att.req_id
    rq.get_visible_or_404(rid, current_user)
    try:
        atts.delete_attachment(aid, current_user)
        flash("附件已删除")
    except ValueError as e:
        flash(str(e))
    return redirect(url_for("requirements.detail", rid=rid) + "#attachments")


@bp.route("/req/<int:rid>/withdraw", methods=["POST"])
@login_required
def withdraw(rid):
    r = rq.get_visible_or_404(rid, current_user)
    try:
        flash(rs.withdraw(r, current_user))
    except rs.RequirementError as e:
        flash(e.message)
    return redirect(url_for("requirements.detail", rid=rid))


@bp.route("/req/<int:rid>/unwithdraw", methods=["POST"])
@login_required
def unwithdraw(rid):
    r = rq.get_visible_or_404(rid, current_user)
    try:
        flash(rs.unwithdraw(r, current_user))
    except rs.RequirementError as e:
        flash(e.message)
    return redirect(url_for("requirements.detail", rid=rid))


@bp.route("/req/<int:rid>/delete", methods=["POST"])
@login_required
def soft_delete(rid):
    r = rq.get_visible_or_404(rid, current_user)
    try:
        flash(rs.soft_delete(r, current_user))
    except rs.RequirementError as e:
        flash(e.message)
    return redirect(url_for("requirements.boards"))


@bp.route("/recycle")
@login_required
def recycle():
    if current_user.role not in ("manager", "admin"):
        abort(403)
    # 回收站同样遵循可见性作用域（仅审核指派项目的经理仅见其范围内需求）
    items = rq.scope(current_user).filter_by(is_deleted=1).order_by(Requirement.id.desc()).all()
    return render_template("recycle.html", items=items)


@bp.route("/req/<int:rid>/restore", methods=["POST"])
@login_required
def restore(rid):
    if current_user.role not in ("manager", "admin"):
        abort(403)
    r = rq.get_visible_or_404(rid, current_user)
    try:
        flash(rs.restore(r, current_user))
    except rs.RequirementError as e:
        flash(e.message)
    return redirect(url_for("requirements.recycle"))


# --------------------------------------------------------------------------- #
# 超时催办（仅项目经理/管理员可发起）
# --------------------------------------------------------------------------- #
@bp.route("/req/<int:rid>/urge", methods=["POST"])
@login_required
def urge(rid):
    if current_user.role not in ("manager", "admin"):
        abort(403)
    r = rq.get_visible_or_404(rid, current_user)
    try:
        flash(rms.urge(r, current_user))
    except ValueError as e:
        flash(str(e))
    return redirect(request.referrer or url_for("requirements.boards"))


@bp.route("/remind/overdue", methods=["POST"])
@login_required
def remind_overdue():
    if current_user.role not in ("manager", "admin"):
        abort(403)
    try:
        cnt = rms.urge_all(current_user)
        flash(f"已催办 {cnt} 条逾期需求" if cnt else "当前没有逾期需求")
    except ValueError as e:
        flash(str(e))
    return redirect(request.referrer or url_for("requirements.dashboard"))
