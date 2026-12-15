# -*- coding: utf-8 -*-
from flask import Blueprint, request, redirect, url_for, flash, abort
from flask_login import login_required, current_user

from app.services import requirement_service as rs
from app.services import requirement_repo as rq
from app.models import Subtask, Requirement
from app.extensions import db

bp = Blueprint("tasks", __name__, url_prefix="")


@bp.route("/req/<int:rid>/subtask", methods=["POST"])
@login_required
def new(rid):
    r = rq.get_visible_or_404(rid, current_user)
    try:
        flash(rs.add_subtask(
            r, current_user, request.form.get("title"),
            request.form.get("assignee_id") or None,
            request.form.get("role_tag", ""),
            request.form.get("deliverable", ""),
            request.form.get("deadline") or None,
            request.form.get("reviewer_id") or None,
            request.form.get("priority") or "中",
            request.form.get("estimate_hours") or 0))
    except rs.RequirementError as e:
        flash(e.message)
    return redirect(url_for("requirements.detail", rid=rid))


@bp.route("/subtask/<int:sid>/update", methods=["POST"])
@login_required
def update(sid):
    s = db.get_or_404(Subtask, sid)
    rq.get_visible_or_404(s.req_id, current_user)
    try:
        flash(rs.update_subtask(
            s, current_user,
            request.form.get("status"),
            request.form.get("progress", 0),
            request.form.get("reviewer_id") or None,
            request.form.get("blocked_reason", ""),
            request.form.get("estimate_hours") or 0,
            request.form.get("actual_hours") or 0,
            request.form.get("priority") or "中"))
    except rs.RequirementError as e:
        flash(e.message)
    return redirect(url_for("requirements.detail", rid=s.req_id))
