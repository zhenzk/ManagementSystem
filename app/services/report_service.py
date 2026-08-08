# -*- coding: utf-8 -*-
"""进度报表：区间统计（每日/每周）+ CSV / Excel 导出。纯 ORM 查询，无裸 SQL。"""
import csv
import io
from datetime import datetime, timedelta

from flask import Response, send_file

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill

from app.extensions import db
from app.models import Requirement, Subtask, Claim, User
from app.utils import now_str
from app.services import requirement_repo as rq
from app.services.visibility import visible_factory_ids

STATUS_NAMES = {"pending": "待经理审核", "approved": "已通过·待认领",
                "rejected": "已驳回", "in_progress": "进行中", "done": "已完成"}
CLAIM_STATUS = {"pending": "待确认", "confirmed": "已确认", "rejected": "已拒绝"}


def _range(kind, day):
    d = datetime.strptime(day, "%Y-%m-%d").date()
    if kind == "weekly":
        start = d - timedelta(days=d.weekday())          # 周一
        end = start + timedelta(days=7)
    else:
        start, end = d, d + timedelta(days=1)
    return start, end


def report_data(kind, day, person_id=None, user=None):
    start, end = _range(kind, day)
    s0, e0 = start.isoformat() + " 00:00:00", end.isoformat() + " 00:00:00"

    # 多工厂可见性 + 软删/撤回过滤
    fac_filter = None
    if user is not None:
        fids = visible_factory_ids(user)
        if fids is not None:
            fac_filter = Requirement.factory_id.in_(fids)
    soft_filter = (Requirement.is_deleted != 1) & (Requirement.withdrawn != 1) & (Requirement.archived != 1)

    req_q = Requirement.query
    if fac_filter is not None:
        req_q = req_q.filter(fac_filter)
    req_q = req_q.filter(soft_filter)

    sub_q = Subtask.query
    if fac_filter is not None:
        sub_q = sub_q.join(Requirement).filter(fac_filter, soft_filter)
    claim_q = Claim.query
    if fac_filter is not None:
        claim_q = claim_q.join(Requirement).filter(fac_filter, soft_filter)

    q_done = sub_q.filter(Subtask.done_at >= s0, Subtask.done_at < e0)
    q_doing = sub_q.filter_by(status="doing")
    q_todo = sub_q.filter_by(status="todo")
    q_new = req_q.filter(Requirement.created_at >= s0, Requirement.created_at < e0)
    q_claim = claim_q.filter(Claim.claimed_at >= s0, Claim.claimed_at < e0)
    q_done_req = req_q.filter(Requirement.completed_at >= s0, Requirement.completed_at < e0)

    if person_id:
        # 用显式列表达式，避免 join(Requirement) 后 filter_by 把 assignee_id 误绑定到 Requirement
        q_done = q_done.filter(Subtask.assignee_id == person_id)
        q_doing = q_doing.filter(Subtask.assignee_id == person_id)
        q_todo = q_todo.filter(Subtask.assignee_id == person_id)
        q_new = q_new.filter(Requirement.submitter_id == person_id)
        q_claim = q_claim.filter(Claim.user_id == person_id)
        q_done_req = q_done_req.filter(Requirement.submitter_id == person_id)

    done_tasks = q_done.order_by(Subtask.done_at).all()
    doing_tasks = q_doing.order_by(Subtask.id).all()
    todo_tasks = q_todo.order_by(Subtask.id).all()
    new_reqs = q_new.order_by(Requirement.id).all()
    claims = q_claim.order_by(Claim.claimed_at).all()
    done_reqs = q_done_req.order_by(Requirement.id).all()

    if person_id:
        u = db.session.get(User, person_id)
        workload = [{
            "display_name": u.display_name if u else "",
            "job_role": u.job_role if u else "",
            "done_cnt": len(done_tasks),
            "doing_cnt": len(doing_tasks),
            "todo_cnt": len(todo_tasks),
        }]
    else:
        rows = (
            db.session.query(
                User.display_name, User.job_role,
                db.func.sum(db.case((Subtask.done_at >= s0, 1), else_=0)),
                db.func.sum(db.case((Subtask.status == "doing", 1), else_=0)),
                db.func.sum(db.case((Subtask.status == "todo", 1), else_=0)),
            )
            .select_from(User)
            .outerjoin(Subtask, Subtask.assignee_id == User.id)
            .filter(User.active == 1)
            .group_by(User.id)
            .order_by(db.func.sum(db.case((Subtask.done_at >= s0, 1), else_=0)).desc())
            .all()
        )
        workload = [{"display_name": r[0], "job_role": r[1],
                     "done_cnt": r[2] or 0, "doing_cnt": r[3] or 0, "todo_cnt": r[4] or 0}
                    for r in rows]

    total = req_q.filter(Requirement.status.in_(["in_progress", "done"])).count()
    done_total = req_q.filter_by(status="done").count()
    rate = round(done_total * 100 / total, 1) if total else 0

    return dict(start=start, end=end, done_tasks=done_tasks, doing_tasks=doing_tasks,
                todo_tasks=todo_tasks, new_reqs=new_reqs, claims=claims,
                done_reqs=done_reqs, workload=workload, rate=rate)


def export_csv(kind, day, person_id, role, user=None):
    data = report_data(kind, day, person_id, user)
    sd = data["start"]
    title = f"{'每周' if kind == 'weekly' else '每日'}进展报表 {sd.isoformat()}"

    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow([title, f"生成时间 {now_str()}"])
    w.writerow([])
    w.writerow(["【当期完成任务】", "所属需求", "负责人", "角色", "完成时间"])
    for t in data["done_tasks"]:
        w.writerow([t.title, _req(t), _who(t.assignee), t.role_tag, t.done_at])
    w.writerow([])
    w.writerow(["【进行中任务】", "所属需求", "负责人", "角色", "进度%", "截止时间"])
    for t in data["doing_tasks"]:
        w.writerow([t.title, _req(t), _who(t.assignee), t.role_tag, t.progress, t.deadline or ""])
    w.writerow([])
    w.writerow(["【未开始/未完成任务】", "所属需求", "负责人", "角色", "截止时间"])
    for t in data["todo_tasks"]:
        w.writerow([t.title, _req(t), _who(t.assignee), t.role_tag, t.deadline or ""])
    w.writerow([])
    w.writerow(["【当期新增需求】", "提交人", "优先级", "状态", "提交时间"])
    for r in data["new_reqs"]:
        w.writerow([r.title, _who(r.submitter), r.priority, STATUS_NAMES.get(r.status, r.status), r.created_at])
    w.writerow([])
    w.writerow(["【当期认领记录】", "认领人", "身份", "状态", "认领时间"])
    for c in data["claims"]:
        w.writerow([_req(c), _who(c.user), "主认领人" if c.is_leader else "协同成员",
                    CLAIM_STATUS.get(c.status, c.status), c.claimed_at])
    w.writerow([])
    w.writerow(["【当期落地需求】", "提交人", "完成时间"])
    for r in data["done_reqs"]:
        w.writerow([r.title, _who(r.submitter), r.completed_at])
    if role != "member" and not person_id:
        w.writerow([])
        w.writerow(["【人员工作量】", "岗位", "当期完成", "进行中", "待开始"])
        for u in data["workload"]:
            w.writerow([u["display_name"], u["job_role"], u["done_cnt"], u["doing_cnt"], u["todo_cnt"]])
        w.writerow([])
        w.writerow(["项目整体完成率", f"{data['rate']}%"])

    out = "﻿" + buf.getvalue()  # BOM 保证 Excel 打开中文不乱码
    fname = f"{kind}_report_{sd.isoformat()}.csv"
    return Response(out, mimetype="text/csv",
                    headers={"Content-Disposition": f"attachment; filename={fname}"})


def export_xlsx(kind, day, person_id, role, user=None):
    """导出带格式的 Excel（.xlsx）。结构与 CSV 一致，多个区块分工作表。"""
    data = report_data(kind, day, person_id, user)
    sd = data["start"]
    title = f"{'每周' if kind == 'weekly' else '每日'}进展报表 {sd.isoformat()}"

    wb = Workbook()
    head_fill = PatternFill("solid", fgColor="206BC4")
    head_font = Font(color="FFFFFF", bold=True)

    def sheet(name, headers, rows):
        ws = wb.create_sheet(title=name[:31])
        ws.append(headers)
        for c in ws[1]:
            c.fill = head_fill
            c.font = head_font
        for row in rows:
            ws.append(row)
        # 简单列宽
        for col in ws.columns:
            width = max((len(str(c.value)) for c in col if c.value is not None), default=8)
            ws.column_dimensions[col[0].column_letter].width = min(max(width + 2, 10), 40)

    sheet("当期完成任务", ["任务", "所属需求", "负责人", "角色", "完成时间"],
          [[t.title, _req(t), _who(t.assignee), t.role_tag, t.done_at] for t in data["done_tasks"]])
    sheet("进行中子任务", ["任务", "所属需求", "负责人", "角色", "进度%", "截止时间"],
          [[t.title, _req(t), _who(t.assignee), t.role_tag, t.progress, t.deadline or ""] for t in data["doing_tasks"]])
    sheet("未开始任务", ["任务", "所属需求", "负责人", "角色", "截止时间"],
          [[t.title, _req(t), _who(t.assignee), t.role_tag, t.deadline or ""] for t in data["todo_tasks"]])
    sheet("当期新增需求", ["需求", "提交人", "优先级", "状态", "提交时间"],
          [[r.title, _who(r.submitter), r.priority, STATUS_NAMES.get(r.status, r.status), r.created_at] for r in data["new_reqs"]])
    sheet("当期认领记录", ["需求", "认领人", "身份", "状态", "认领时间"],
          [[_req(c), _who(c.user), "主认领人" if c.is_leader else "协同成员",
            CLAIM_STATUS.get(c.status, c.status), c.claimed_at] for c in data["claims"]])
    sheet("当期落地需求", ["需求", "提交人", "完成时间"],
          [[r.title, _who(r.submitter), r.completed_at] for r in data["done_reqs"]])
    if role != "member" and not person_id:
        wrows = [[u["display_name"], u["job_role"], u["done_cnt"], u["doing_cnt"], u["todo_cnt"]]
                 for u in data["workload"]]
        wrows.append(["项目整体完成率", "", f"{data['rate']}%", "", ""])
        sheet("人员工作量", ["成员", "岗位", "当期完成", "进行中", "待开始"], wrows)

    # 删除默认空表，重命名首表为概览
    if "Sheet" in wb.sheetnames:
        del wb["Sheet"]
    ws0 = wb.active
    ws0.title = "概览"
    ws0.append([title, f"生成时间 {now_str()}"])

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    fname = f"{kind}_report_{sd.isoformat()}.xlsx"
    return send_file(buf, mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                     as_attachment=True, download_name=fname)


def _req(obj):
    return obj.requirement.title if obj.requirement else ""


def _who(user):
    return user.display_name if user else ""
