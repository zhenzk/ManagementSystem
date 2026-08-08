# -*- coding: utf-8 -*-
"""静态页面：使用引导（由仪表盘引导卡承载）/ BI 数据大屏。"""
from flask import Blueprint, render_template
from flask_login import login_required, current_user

from app.services import bi_service

bp = Blueprint("pages", __name__, url_prefix="")


@bp.route("/bi")
@login_required
def bi():
    """BI 数据大屏：全屏看板，适合投屏/会议室展示。"""
    data = bi_service.bi_data(current_user)
    return render_template("bi.html", **data)
