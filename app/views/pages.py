# -*- coding: utf-8 -*-
"""静态页面：使用引导（由仪表盘引导卡承载）/ BI 数据大屏。"""
from flask import Blueprint, jsonify, render_template
from flask_login import login_required, current_user
from sqlalchemy import text

from app.extensions import db
from app.services import bi_service

bp = Blueprint("pages", __name__, url_prefix="")


@bp.route("/healthz")
def healthz():
    """健康检查：给 Docker / 反向代理 / 运维探活使用，不要求登录。"""
    db.session.execute(text("SELECT 1"))
    return jsonify(status="ok")


@bp.route("/showcase")
def showcase():
    """项目介绍落地页：面向 GitHub 访客 / 演示场景，无需登录。"""
    return render_template("showcase.html")


@bp.route("/bi")
@login_required
def bi():
    """BI 数据大屏：全屏看板，适合投屏/会议室展示。"""
    data = bi_service.bi_data(current_user)
    return render_template("bi.html", **data)
