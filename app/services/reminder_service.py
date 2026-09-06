# -*- coding: utf-8 -*-
"""超时催办：对逾期未完成任务主动发起站内提醒。

- overdue(user)：返回当前用户在可见范围内的逾期需求（未完结 + 已过期望完成日期）。
- urge(req, actor)：向提交人 + 主认领人 + 经理/管理员发送催办通知，并记录催办时间（去重）。
- urge_all(actor)：批量催办可见范围内全部逾期项，返回条数。
仅项目经理/管理员可发起催办（由路由层把关）。
"""
from datetime import date, datetime

from app.extensions import db
from app.models import Requirement, Claim, User, Subtask
from app.services import requirement_repo as rq
from app.services import notification_service as ns
from app.services import webhook_service as wh
from app.utils import now_str, audit

# 同一条需求两次催办的最小间隔（小时），避免短时间内重复催办打扰
URGE_COOLDOWN_HOURS = 24


def overdue(user):
    """可见范围内的逾期需求（未完结且已过期望完成日期）。"""
    today = date.today().isoformat()
    return rq.active_scope(user).filter(
        Requirement.status.notin_(["done", "rejected"]),
        Requirement.deadline.isnot(None),
        Requirement.deadline < today,
    ).order_by(Requirement.deadline).all()


def overdue_subtasks(user):
    """可见范围内逾期的子任务（未完成且已过截止时间）。

    子任务可见性随需求作用域收窄（IN 子查询），已排除软删/撤回/归档需求。
    """
    today = date.today().isoformat()
    visible_req_ids = rq.active_scope(user).with_entities(Requirement.id).subquery()
    return (Subtask.query
            .filter(Subtask.req_id.in_(db.select(visible_req_ids)))
            .filter(
                Subtask.status != "done",
                Subtask.deadline.isnot(None),
                Subtask.deadline < today,
            )
            .order_by(Subtask.deadline).all())


def urge_subtask(subtask, actor):
    """对单个逾期子任务发起催办：通知负责人 + 主认领人 + 需求提交人。"""
    if subtask.status == "done":
        raise ValueError("该子任务已完成，无需催办")
    if not subtask.deadline or subtask.deadline >= date.today().isoformat():
        raise ValueError("该子任务尚未逾期")
    req = subtask.requirement
    uids = {uid for uid in (subtask.assignee_id, req.submitter_id) if uid}
    leader = Claim.query.filter_by(req_id=req.id, is_leader=1).first()
    if leader:
        uids.add(leader.user_id)
    for uid in uids - {actor.id}:
        ns.notify(uid,
                  f"子任务《{subtask.title}》（需求 {req.req_no or f'#{req.id}'}）已逾期"
                  f"（截止 {subtask.deadline}），请尽快处理",
                  link=f"/req/{req.id}", action="子任务催办")
    audit(actor, "子任务催办", f"subtask#{subtask.id} req#{req.id}")
    db.session.commit()
    return "已发送子任务催办提醒"


def _recipients(req):
    """催办通知接收人：提交人 + 主认领人（去重）。"""
    uids = set()
    if req.submitter_id:
        uids.add(req.submitter_id)
    leader = Claim.query.filter_by(req_id=req.id, is_leader=1).first()
    if leader:
        uids.add(leader.user_id)
    return uids


def urge(req, actor):
    """对单条需求发起催办。返回提示语。"""
    if req.status in ("done", "rejected"):
        raise ValueError("该需求已完结，无需催办")
    if not req.deadline or req.deadline >= date.today().isoformat():
        raise ValueError("该需求尚未逾期")
    # 频控：冷却时间内不再重复催办
    if req.last_reminded_at:
        last = None
        try:
            last = datetime.strptime(req.last_reminded_at, "%Y-%m-%d %H:%M:%S")
        except ValueError:
            pass  # 时间格式异常不阻断正常催办
        if last is not None and (datetime.now() - last).total_seconds() < URGE_COOLDOWN_HOURS * 3600:
            raise ValueError(f"{URGE_COOLDOWN_HOURS} 小时内已催办，请稍后再试")
    try:
        link = f"/req/{req.id}"
        for uid in _recipients(req):
            ns.notify(uid, f"需求《{req.title}》已逾期（期望 {req.deadline}），请尽快处理",
                      link=link, action="逾期催办")
        # 仅通知该需求相关的审批人（项目负责经理 + 审核所有项目的经理 + 管理员），
        # 不再广播给“仅审核指派项目”且看不到该需求的经理。
        ns.notify_project_approvers(req, f"「{actor.display_name}」催办了逾期需求《{req.title}》",
                           link=link, action="逾期催办", exclude_user_id=actor.id)
        # 预留接口：若管理员在系统设置中开启了企微/钉钉 webhook，则同步推送群消息
        # （默认关闭，未启用时 deliver() 直接返回 False，不产生任何网络请求）
        wh.deliver(f"【需求逾期催办】{req.title}",
                   f"期望完成：{req.deadline}\n提交人：{req.submitter.display_name if req.submitter else '?'}\n催办人：{actor.display_name}")
        req.last_reminded_at = now_str()
        audit(actor, "逾期催办", f"#{req.id}")
        db.session.commit()
        return "已发送催办提醒"
    except Exception:
        db.session.rollback()
        raise ValueError("催办失败，请重试")


def urge_all(actor):
    """批量催办可见范围内全部逾期项（需求 + 子任务）。返回处理条数。"""
    cnt = 0
    for r in overdue(actor):
        try:
            urge(r, actor)
            cnt += 1
        except Exception:
            db.session.rollback()
    for st in overdue_subtasks(actor):
        try:
            urge_subtask(st, actor)
            cnt += 1
        except Exception:
            db.session.rollback()
    return cnt
