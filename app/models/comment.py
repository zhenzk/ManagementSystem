# -*- coding: utf-8 -*-
from app.extensions import db


class Comment(db.Model):
    __tablename__ = "comments"

    id = db.Column(db.Integer, primary_key=True)
    req_id = db.Column(db.Integer, db.ForeignKey("requirements.id"), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    parent_id = db.Column(db.Integer, db.ForeignKey("comments.id"), nullable=True)  # 回复哪条评论
    content = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.String(32), nullable=False)

    user = db.relationship("User", foreign_keys=[user_id], lazy="joined")
    requirement = db.relationship("Requirement", foreign_keys=[req_id], backref="comments")
    replies = db.relationship(
        "Comment", backref=db.backref("parent", remote_side=[id]),
        lazy="joined", cascade="all, delete-orphan",
        order_by="Comment.id",
    )
