# -*- coding: utf-8 -*-
"""系统配置读写（键值对）。"""
from app.extensions import db
from app.models import Setting

TRUE_SET = {"1", "true", "True", "yes", "on", "YES", "ON"}


def get_str(key, default=""):
    s = Setting.query.filter_by(key=key).first()
    return s.value if s else default


def get_bool(key, default=False):
    s = Setting.query.filter_by(key=key).first()
    if not s:
        return default
    return str(s.value).strip() in TRUE_SET


def set_setting(key, value):
    s = Setting.query.filter_by(key=key).first()
    if s:
        s.value = str(value)
    else:
        db.session.add(Setting(key=key, value=str(value)))
    db.session.commit()
