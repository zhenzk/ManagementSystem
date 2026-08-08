# -*- coding: utf-8 -*-
"""工厂（多工厂维度）。本期不物理隔离，仅用于可见性过滤。"""
from app.extensions import db


class Factory(db.Model):
    __tablename__ = "factories"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(64), nullable=False, unique=True, index=True)
    code = db.Column(db.String(32), default="")          # 工厂编码（可选）
    created_at = db.Column(db.String(32), nullable=False)
