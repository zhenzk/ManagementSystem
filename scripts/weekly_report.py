# -*- coding: utf-8 -*-
"""周报自动推送脚本：汇总上一自然周的需求进展，推送到企微/钉钉群（webhook）。

用法（项目根目录执行，建议每周一早上由任务计划程序/cron 调用）：
    python scripts/weekly_report.py

行为：
- 统计区间 = 上周一 00:00 ~ 本周一 00:00（自然周）；
- 汇总：新增需求、审核通过、完成、关闭、当前逾期数、人员完成子任务排行；
- 已在系统设置开启 webhook（企微/钉钉）时推送群消息；未开启则仅打印到控制台。
"""
import os
import sys
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import create_app
from app.extensions import db
from app.models import Requirement, Subtask, User
from app.services import webhook_service as wh
from app.utils import now_str


def _last_week():
    today = datetime.now().date()
    this_monday = today - timedelta(days=today.weekday())
    start = this_monday - timedelta(weeks=1)
    return start, this_monday


def _fmt_no(r):
    return r.req_no or f"#{r.id}"


def build_report():
    start, end = _last_week()
    s0, e0 = start.isoformat() + " 00:00:00", end.isoformat() + " 00:00:00"
    base = Requirement.query.filter(
        Requirement.is_deleted != 1, Requirement.withdrawn != 1, Requirement.archived != 1)

    new_reqs = base.filter(Requirement.created_at >= s0, Requirement.created_at < e0).count()
    approved = base.filter(Requirement.reviewed_at >= s0, Requirement.reviewed_at < e0).count()
    completed = base.filter(Requirement.completed_at >= s0, Requirement.completed_at < e0).count()
    closed = base.filter(Requirement.closed_at >= s0, Requirement.closed_at < e0).count()
    today_s = datetime.now().strftime("%Y-%m-%d")
    overdue = base.filter(
        Requirement.status.notin_(["done", "closed", "rejected"]),
        Requirement.deadline.isnot(None), Requirement.deadline < today_s).count()

    # 人员维度：本周完成子任务数（按完成人=子任务负责人近似，工时取实际工时）
    subs = (Subtask.query.join(Requirement, Subtask.req_id == Requirement.id)
            .filter(Requirement.is_deleted != 1, Requirement.withdrawn != 1,
                    Subtask.done_at >= s0, Subtask.done_at < e0,
                    Subtask.assignee_id.isnot(None)).all())
    by_person = {}
    for s in subs:
        cnt, hrs = by_person.get(s.assignee_id, (0, 0.0))
        by_person[s.assignee_id] = (cnt + 1, hrs + float(s.actual_hours or s.estimate_hours or 0))
    ranking = sorted(by_person.items(), key=lambda kv: (-kv[1][0], kv[0]))

    # 逾期 Top 清单（最多 5 条）
    overdue_list = (base.filter(
        Requirement.status.notin_(["done", "closed", "rejected"]),
        Requirement.deadline.isnot(None), Requirement.deadline < today_s)
        .order_by(Requirement.deadline).limit(5).all())

    lines = [
        f"【需求周报】{start.isoformat()} ~ {end.isoformat()}",
        f"新增 {new_reqs} ｜ 审核通过 {approved} ｜ 完成 {completed} ｜ 关闭 {closed}",
        f"当前逾期未结 {overdue} 项",
    ]
    if ranking:
        lines.append("—— 本周成员完成子任务 ——")
        for uid, (cnt, hrs) in ranking[:8]:
            u = db.session.get(User, uid)
            name = u.display_name if u else f"用户{uid}"
            lines.append(f"· {name}：{cnt} 项 / {hrs:.1f}h")
    if overdue_list:
        lines.append("—— 逾期未结（最久优先）——")
        for r in overdue_list:
            owner = ""
            leader = next((c for c in r.claims if c.is_leader), None)
            who = r.assignee.display_name if r.assignee else (leader.user.display_name if leader and leader.user else "")
            if who:
                owner = f"（{who}）"
            lines.append(f"· {_fmt_no(r)} {r.title} 截止 {r.deadline}{owner}")
    return "\n".join(lines)


if __name__ == "__main__":
    app = create_app()
    with app.app_context():
        text = build_report()
        print(text)
        if wh.deliver(text):
            print(f"[{now_str()}] 周报已推送到群 webhook")
        else:
            print(f"[{now_str()}] 未启用 webhook，周报仅打印（可在系统设置开启）")
