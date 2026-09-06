# -*- coding: utf-8 -*-
"""一键演示数据：向当前库写入一套可评估的样例（幂等，重复调用自动跳过）。

设计约束：
- 仅管理员可触发（路由层把关）；
- 幂等：存在演示用户 zhangwei 时直接返回 False，不重复灌入；
- 防呆：当前库已有 5 个以上真实需求时拒绝，避免污染生产数据；
- 覆盖全流程状态（待审/已通过/进行中/测试/已完成/已驳回/逾期），让看板、排期板、
  负载、报表立即"活"起来。
"""
from datetime import datetime, timedelta

from app.extensions import db
from app.models import User, Project, Requirement, Claim, Subtask, Factory, RoleTag
from app.utils import now_str

DEMO_FLAG_USER = "zhangwei"


def seed_demo_data():
    """写入演示数据。返回 (ok, message)。"""
    if User.query.filter_by(username=DEMO_FLAG_USER).first():
        return False, "演示数据已存在，无需重复生成"
    if Requirement.query.count() > 5:
        return False, "当前库已有较多真实需求，为避免混淆已停止灌入演示数据"

    now = datetime.now()

    def ts(offset_days=0, hour=9):
        return (now + timedelta(days=offset_days)).replace(
            hour=hour, minute=0, second=0, microsecond=0).strftime("%Y-%m-%d %H:%M:%S")

    def day(offset):
        return (now + timedelta(days=offset)).strftime("%Y-%m-%d")

    admin = User.query.filter_by(role="admin").first()
    manager = User.query.filter_by(role="manager").first() or admin

    # 演示成员
    demo_users = {}
    for uname, disp, dept, title in (
            ("zhangwei", "张伟", "设备部", "设备工程师"),
            ("lina", "李娜", "工艺部", "工艺工程师"),
            ("wangfang", "王芳", "品质部", "品质主管")):
        u = User.query.filter_by(username=uname).first()
        if not u:
            u = User(username=uname, display_name=disp, role="member", dept_name=dept,
                     title=title, factory_id=admin.factory_id if admin else None,
                     active=1, created_at=ts(-30))
            u.set_password("demo1234")
            db.session.add(u)
        demo_users[uname] = u
    db.session.flush()

    # 角色标签
    for t in ("前端", "后端", "测试", "设计", "运维", "设备", "工艺"):
        if not RoleTag.query.filter_by(name=t).first():
            db.session.add(RoleTag(name=t))
    db.session.flush()

    # 项目
    p = Project.query.filter_by(name="车间数字化改造").first()
    if not p:
        p = Project(code="PRJ-DEMO-001", name="车间数字化改造",
                    goal="三个月内将车间报修/备件/点检流程全部线上化",
                    owner_id=manager.id, phase="build", status="active", priority="高",
                    start_date=day(-20), end_date=day(70),
                    factory_id=admin.factory_id if admin else None, active=1,
                    created_at=ts(-20))
        db.session.add(p)
        db.session.flush()
        if manager:
            p.managers.append(manager)
        for u in demo_users.values():
            p.members.append(u)

    def add_req(title, desc, status, priority, submitter, **kw):
        r = Requirement(
            title=title, description=desc, scene=kw.get("scene", ""),
            expect=kw.get("expect", ""), priority=priority,
            category=kw.get("category", "设备管理"), project_id=kw.get("project_id"),
            status=status, submitter_id=submitter.id,
            factory_id=submitter.factory_id, created_at=kw.get("created_at", ts(0)),
            deadline=kw.get("deadline"), req_no="PENDING",
            planned_start=kw.get("planned_start"), planned_end=kw.get("planned_end"),
        )
        db.session.add(r)
        db.session.flush()
        r.req_no = f"REQ-{r.created_at[:7].replace('-', '')}-{r.id:04d}"
        if kw.get("reviewed"):
            r.reviewed_by = manager.id
            r.reviewed_at = kw.get("reviewed_at", ts(-1))
        if status == "rejected":
            r.reject_reason = kw.get("reason", "请补充应用场景与预期效果")
        if kw.get("leader"):
            db.session.add(Claim(req_id=r.id, user_id=kw["leader"].id, is_leader=1,
                                 status="confirmed", claimed_at=ts(-1),
                                 confirmed_at=ts(-1), confirmed_by=manager.id))
        if kw.get("subtasks"):
            for st_title, st_status, hours, assignee, dl in kw["subtasks"]:
                db.session.add(Subtask(
                    req_id=r.id, title=st_title, assignee_id=assignee.id,
                    status=st_status, progress=100 if st_status == "done" else 40,
                    estimate_hours=hours, deadline=dl, created_at=ts(-1),
                    done_at=ts(0) if st_status == "done" else None,
                ))
        return r

    u1, u2, u3 = demo_users["zhangwei"], demo_users["lina"], demo_users["wangfang"]

    add_req("空压机房温度远程监控", "空压机房夏季温度过高无告警，希望接入温度传感并超限推送",
            "pending", "高", u1, project_id=p.id, deadline=day(7),
            scene="夏季连续两次因高温停机", expect="超 45℃ 企业微信告警")
    add_req("备件申领扫码出库", "备件领用仍用纸质单，希望扫码出库自动扣库存",
            "approved", "中", u2, project_id=p.id, deadline=day(21), reviewed=True)
    add_req("设备点检电子化看板", "日点检表电子化，异常项自动汇总到车间看板",
            "in_progress", "高", u3, project_id=p.id, deadline=day(-2), reviewed=True,
            leader=u3, planned_start=day(-5), planned_end=day(12),
            subtasks=[("点检表单设计", "done", 8, u3, day(-3)),
                      ("看板页面开发", "doing", 24, u1, day(6)),
                      ("异常汇总报表", "todo", 12, u2, day(10))])
    add_req("月度能耗报表自动化", "每月手工汇总三表能耗，希望自动生成月报",
            "testing", "中", u2, project_id=p.id, deadline=day(3), reviewed=True,
            leader=u2, subtasks=[("数据采集脚本", "done", 10, u2, day(-2)),
                                 ("报表模板", "done", 6, u3, day(-1))])
    add_req("老车间照明分区分时控制", "照明整夜常亮，希望分区分时自动控制",
            "done", "低", u1, project_id=p.id, deadline=day(-6), reviewed=True,
            leader=u1, subtasks=[("方案设计", "done", 6, u1, day(-12)),
                                 ("改造实施", "done", 20, u1, day(-8))])
    add_req("叉车充电区监控接入", "叉车充电区无监控，存在安全隐患",
            "pending", "中", u3, project_id=p.id, deadline=day(14))
    add_req("工具室门禁与工位绑定", "工具借用无记录，希望门禁绑定工号",
            "rejected", "低", u1, project_id=p.id, reviewed=True,
            reason="涉及门禁厂商改造，先走线下评审，暂不立项")
    add_req("车间网络覆盖补点", "西北角无线信号弱，扫码报修经常失败",
            "in_progress", "高", u2, project_id=p.id, deadline=day(-1), reviewed=True,
            leader=u2, planned_start=day(-2), planned_end=day(5),
            subtasks=[("点位勘测", "done", 4, u2, day(-1)),
                      ("AP 安装调试", "doing", 8, u1, day(3))])

    db.session.commit()
    return True, "演示数据已生成：8 条需求覆盖全流程状态，含项目、排期与子任务"
