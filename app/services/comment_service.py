# -*- coding: utf-8 -*-
"""需求评论 / 讨论区业务。评论可见性跟随需求本身（同工厂/角色可见）。"""
from app.extensions import db
from app.models import Comment
from app.utils import now_str, audit
from app.services import notification_service as ns


def add_comment(requirement, actor, content, parent_id=None):
    content = (content or "").strip()
    if not content:
        raise ValueError("评论内容不能为空")
    parent = None
    if parent_id:
        parent = (db.session.get(Comment, int(parent_id))
                  if str(parent_id).isdigit() else None)
        if not parent or parent.req_id != requirement.id:
            raise ValueError("回复的评论不存在")
    c = Comment(
        req_id=requirement.id,
        user_id=actor.id,
        parent_id=parent.id if parent else None,
        content=content,
        created_at=now_str(),
    )
    db.session.add(c)
    audit(actor, "评论需求", f"#{requirement.id}")
    # 通知提交人（不重复通知自己）
    if requirement.submitter_id and requirement.submitter_id != actor.id:
        ns.notify(requirement.submitter_id,
                  f"{actor.display_name} 在需求《{requirement.title}》中发表了评论",
                  link=f"/req/{requirement.id}", action="评论")
    db.session.commit()
    return c


def delete_comment(cid, actor):
    c = db.session.get(Comment, cid)
    if not c:
        raise ValueError("评论不存在")
    if c.user_id != actor.id and actor.role not in ("manager", "admin"):
        raise ValueError("只能删除自己发表的评论")
    db.session.delete(c)
    db.session.commit()
    return True
