# -*- coding: utf-8 -*-
from app.extensions import db


class Subtask(db.Model):
    __tablename__ = "subtasks"

    id = db.Column(db.Integer, primary_key=True)
    req_id = db.Column(db.Integer, db.ForeignKey("requirements.id"), nullable=False, index=True)
    title = db.Column(db.String(255), nullable=False)
    assignee_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    role_tag = db.Column(db.String(32), default="")     # 前端/后端/测试/设计/运维/产品
    deliverable = db.Column(db.Text, default="")        # 交付标准
    deadline = db.Column(db.String(32))
    status = db.Column(db.String(16), nullable=False, default="todo")  # todo/doing/done
    progress = db.Column(db.Integer, nullable=False, default=0)        # 0-100
    created_at = db.Column(db.String(32), nullable=False)
    done_at = db.Column(db.String(32))

    assignee = db.relationship("User", foreign_keys=[assignee_id], lazy="joined")
