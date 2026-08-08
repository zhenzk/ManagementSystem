# -*- coding: utf-8 -*-
"""站内通知：投递、查询、标记已读。"""
from app.extensions import db
from app.models import Notification, User
from app.utils import now_str


def notify(user_id, title, link="", action="", actor_id=None):
    """写入一条通知（随调用方事务一起提交，这里不单独 commit）。"""
    if not user_id:
        return
    db.session.add(Notification(
        user_id=user_id, actor_id=actor_id, action=action,
        title=title, link=link or "", is_read=0, created_at=now_str(),
    ))


def notify_managers(title, link="", action="", exclude_user_id=None):
    """通知所有项目经理与管理员（排除某人）。"""
    for u in User.query.filter(User.role.in_(["manager", "admin"])).all():
        if u.id == exclude_user_id:
            continue
        notify(u.id, title, link=link, action=action)


def notify_project_approvers(requirement, title, link="", action="", exclude_user_id=None):
    """提交需求时定向通知审批人：

    - 有项目：该项目的所有负责经理 + 所有「审核所有项目」的经理 + 管理员；
    - 无项目：仅「审核所有项目」的经理 + 管理员（仅审核指派项目的经理看不到、也不能审）。
    """
    target_ids = set()
    project = None
    if requirement is not None and requirement.project_id:
        from app.models import Project
        project = db.session.get(Project, requirement.project_id)
    if project is not None:
        for m in project.managers:
            target_ids.add(m.id)
    for u in User.query.filter(User.role.in_(["manager", "admin"])).all():
        # 审核所有项目的经理 / 管理员 恒收；仅审核指派项目的经理仅在该项目才收到（上面已加）
        if u.role == "admin" or getattr(u, "manager_scope", "all") == "all":
            target_ids.add(u.id)
    for uid in target_ids:
        if not uid or uid == exclude_user_id:
            continue
        notify(uid, title, link=link, action=action)


def unread_count(user_id):
    if not user_id:
        return 0
    return Notification.query.filter_by(user_id=user_id, is_read=0).count()


def recent(user_id, limit=8):
    if not user_id:
        return []
    return Notification.query.filter_by(user_id=user_id) \
        .order_by(Notification.id.desc()).limit(limit).all()


def all_for(user_id):
    if not user_id:
        return []
    return Notification.query.filter_by(user_id=user_id) \
        .order_by(Notification.id.desc()).all()


def mark_read(nid, user_id):
    n = db.session.get(Notification, nid)
    if n and n.user_id == user_id:
        n.is_read = 1
        db.session.commit()


def mark_all_read(user_id):
    if not user_id:
        return
    Notification.query.filter_by(user_id=user_id, is_read=0).update({"is_read": 1})
    db.session.commit()
