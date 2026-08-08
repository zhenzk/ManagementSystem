# -*- coding: utf-8 -*-
from app.extensions import db


class Attachment(db.Model):
    __tablename__ = "attachments"

    id = db.Column(db.Integer, primary_key=True)
    req_id = db.Column(db.Integer, db.ForeignKey("requirements.id"), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    filename = db.Column(db.String(255), nullable=False)   # 原始文件名
    saved_name = db.Column(db.String(255), nullable=False)  # 实际存储文件名
    size = db.Column(db.Integer, default=0)
    created_at = db.Column(db.String(32), nullable=False)

    user = db.relationship("User", foreign_keys=[user_id], lazy="joined")
    requirement = db.relationship("Requirement", foreign_keys=[req_id], backref="attachments")
