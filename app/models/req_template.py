# -*- coding: utf-8 -*-
"""需求模板：把高频需求的结构固化为模板，现场提报时一键预填，降低填写成本。"""
from app.extensions import db


class RequisitionTemplate(db.Model):
    __tablename__ = "req_templates"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(64), nullable=False)         # 模板名称
    category = db.Column(db.String(32), default="通用")        # 分类
    title = db.Column(db.String(255), default="")             # 标题模板
    description = db.Column(db.Text, default="")               # 背景/描述模板
    scene = db.Column(db.Text, default="")                    # 应用场景模板
    expect = db.Column(db.Text, default="")                   # 预期效果模板
    priority = db.Column(db.String(8), default="中")          # 高/中/低
    created_by = db.Column(db.Integer, db.ForeignKey("users.id"))
    created_at = db.Column(db.String(32), nullable=False)
