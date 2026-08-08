# -*- coding: utf-8 -*-
from flask import Blueprint, render_template, redirect, url_for, request
from flask_login import login_required, current_user

from app.services import notification_service as ns

bp = Blueprint("notifications", __name__, url_prefix="")


@bp.route("/notifications")
@login_required
def list():
    items = ns.all_for(current_user.id)
    ns.mark_all_read(current_user.id)
    return render_template("notifications.html", items=items)


@bp.route("/notifications/read/<int:nid>")
@login_required
def read_one(nid):
    ns.mark_read(nid, current_user.id)
    return redirect(request.args.get("next") or url_for("requirements.dashboard"))


@bp.route("/notifications/read-all")
@login_required
def read_all():
    ns.mark_all_read(current_user.id)
    return redirect(request.referrer or url_for("requirements.dashboard"))
