# -*- coding: utf-8 -*-
from app.extensions import db


class Claim(db.Model):
    __tablename__ = "claims"

    id = db.Column(db.Integer, primary_key=True)
    req_id = db.Column(db.Integer, db.ForeignKey("requirements.id"), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    is_leader = db.Column(db.Integer, nullable=False, default=0)  # 主认领人
    status = db.Column(db.String(16), nullable=False, default="pending")  # pending/confirmed/rejected
    claimed_at = db.Column(db.String(32), nullable=False)
    confirmed_at = db.Column(db.String(32))
    confirmed_by = db.Column(db.Integer)

    __table_args__ = (
        db.UniqueConstraint("req_id", "user_id", name="uq_req_user"),
    )
    user = db.relationship("User", foreign_keys=[user_id], lazy="joined")
