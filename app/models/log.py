# -*- coding: utf-8 -*-
from app.extensions import db


class LoginLog(db.Model):
    __tablename__ = "login_logs"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, nullable=False, index=True)
    ip = db.Column(db.String(64))
    user_agent = db.Column(db.String(255))
    login_time = db.Column(db.String(32), nullable=False)
    logout_time = db.Column(db.String(32))


class OpLog(db.Model):
    __tablename__ = "op_logs"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer)
    action = db.Column(db.String(64), nullable=False)
    detail = db.Column(db.Text)
    ip = db.Column(db.String(64))
    created_at = db.Column(db.String(32), nullable=False)


class RoleTag(db.Model):
    __tablename__ = "role_tags"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(32), unique=True, nullable=False)
