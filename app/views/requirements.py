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
    can_finish = (is_leader or current_user.role in ("manager", "admin")) and r.status == "in_progress"
    can_accept = (r.submitter_id == current_user.id or current_user.role in ("manager", "admin")) and r.status == "testing"
    can_reopen = can_accept
    can_close = (r.submitter_id == current_user.id or current_user.role in ("manager", "admin")) and r.status in ("testing", "done")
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
    return render_template("req_detail.html", r=r, claims=claims, subtasks=subtasks,
                           my_claim=my_claim, leader=leader, is_leader=is_leader,
                           members=members, role_tags=role_tags,
                           can_review=can_review, can_plan=can_plan, can_finish=can_finish,
                           can_accept=can_accept, can_reopen=can_reopen, can_close=can_close,
                           can_withdraw=can_withdraw, can_delete=can_delete,
                           can_archive=can_archive,
                           project_managers=project_managers,
                           comments=comments, attachments=attachments)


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
