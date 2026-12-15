# -*- coding: utf-8 -*-
from flask import Blueprint, request, redirect, url_for, flash, abort
from flask_login import login_required, current_user

from app.services import requirement_service as rs
from app.services import requirement_repo as rq
from app.models import Claim, Requirement
from app.extensions import db

bp = Blueprint("claims", __name__, url_prefix="")


@bp.route("/req/<int:rid>/claim", methods=["POST"])
@login_required
def claim(rid):
    r = rq.get_visible_or_404(rid, current_user)
    try:
        flash(rs.claim(r, current_user))
    except rs.RequirementError as e:
        flash(e.message)
    return redirect(url_for("requirements.detail", rid=rid))


@bp.route("/claim/<int:cid>/decide", methods=["POST"])
@login_required
def decide(cid):
    c = db.get_or_404(Claim, cid)
    rq.get_visible_or_404(c.req_id, current_user)
    try:
        flash(rs.decide_claim(c, current_user, request.form.get("action")))
    except rs.RequirementError as e:
        flash(e.message)
    return redirect(url_for("requirements.detail", rid=c.req_id))
