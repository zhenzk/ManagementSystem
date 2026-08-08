# -*- coding: utf-8 -*-
from app.extensions import db


class Notification(db.Model):
    """站内通知：用于顶栏铃铛。按 user_id 投递，标记已读。"""
    __tablename__ = "notifications"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    actor_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    action = db.Column(db.String(64), default="")
    title = db.Column(db.String(255), nullable=False)
    link = db.Column(db.String(255), default="")
    is_read = db.Column(db.Integer, nullable=False, default=0)  # 0/1
    created_at = db.Column(db.String(32), nullable=False)

    user = db.relationship("User", foreign_keys=[user_id], backref="notifications")
