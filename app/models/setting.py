# -*- coding: utf-8 -*-
from app.extensions import db


class Setting(db.Model):
    """系统配置键值对（管理员可配置项）。"""
    __tablename__ = "settings"

    id = db.Column(db.Integer, primary_key=True)
    key = db.Column(db.String(64), unique=True, nullable=False, index=True)
    value = db.Column(db.Text, default="")
