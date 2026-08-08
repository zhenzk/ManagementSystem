# -*- coding: utf-8 -*-
"""生成 README 截图用的演示数据（写入独立 demo.db，不影响正式数据）。

用法：
    python tools/seed_demo.py
然后用 demo 库启动：
    REQ_MANAGE_DB_URI=sqlite:///demo.db python launch.py
演示账号：manager / demo1234（项目经理）、admin / demo1234（管理员）
"""
import os
import sys
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["REQ_MANAGE_DB_URI"] = "sqlite:///demo.db"

from app import create_app
from app.extensions import db
from app.models import (Factory, User, Project, Requirement, Claim, Subtask,
                        Comment, RoleTag)

NOW = datetime.now()


def ts(d):
    return d.strftime("%Y-%m-%d %H:%M:%S")


def day(offset):
    return (NOW + timedelta(days=offset)).strftime("%Y-%m-%d")


def main():
    app = create_app()
    with app.app_context():
        # 幂等：已有演示数据则跳过
        if User.query.filter_by(username="zhangwei").first():
            print("demo.db 已有数据，跳过")
            return

        fa = Factory(name="一厂", code="FA", created_at=ts(NOW))
        fb = Factory(name="二厂", code="FB", created_at=ts(NOW))
        db.session.add_all([fa, fb])
        db.session.flush()

        def mkuser(username, name, role, factory, job="", scope="all"):
            u = User(username=username, display_name=name, role=role,
                     factory_id=factory.id, factory=factory.name, job_role=job,
                     active=1, force_reset=0, manager_scope=scope,
                     created_at=ts(NOW - timedelta(days=60)))
            u.set_password("demo1234")
            db.session.add(u)
            return u

        admin = User.query.filter_by(username="admin").first()
        if admin:  # 复用自动播种的 admin，统一演示口令并跳过强制改密
            admin.set_password("demo1234")
            admin.force_reset = 0
            admin.factory_id, admin.factory = fa.id, fa.name
        old_mgr = User.query.filter_by(username="manager").first()
        if old_mgr:  # 停用默认 manager 账号，截图中使用中文名的张伟
            old_mgr.active = 0
            old_mgr.set_password("demo1234")
            old_mgr.force_reset = 0
        mgr = mkuser("zhangwei", "张伟", "manager", fa, "管理")
        li = mkuser("liyan", "李妍", "member", fa, "工艺工程师")
        wang = mkuser("wangqiang", "王强", "member", fa, "设备工程师")
        chen = mkuser("chenjing", "陈静", "member", fb, "IT工程师")
        zhao = mkuser("zhaolei", "赵磊", "member", fb, "质量工程师")
        db.session.flush()

        p1 = Project(name="数字化车间改造", description="车间设备联网与数据采集",
                     factory_id=fa.id, active=1, created_at=ts(NOW))
        p2 = Project(name="MES系统二期", description="生产执行系统功能扩展",
                     factory_id=fb.id, active=1, created_at=ts(NOW))
        db.session.add_all([p1, p2])
        db.session.flush()
        p1.managers.append(mgr)
        p2.managers.append(mgr)

        def mkreq(title, status, submitter, factory, priority="中", category="通用",
                  project=None, desc="", scene="", expect="", days_ago=5,
                  deadline_offset=14, reviewed=False, done_days_ago=None):
            r = Requirement(
                title=title, description=desc or f"{title}的详细背景与描述。",
                scene=scene or "车间现场日常使用场景。",
                expect=expect or "提升效率、减少人工统计。",
                priority=priority, category=category, status=status,
                submitter_id=submitter.id, factory_id=factory.id,
                project_id=project.id if project else None,
                created_at=ts(NOW - timedelta(days=days_ago)),
                deadline=day(deadline_offset),
            )
            if reviewed:
                r.reviewed_by = mgr.id
                r.reviewed_at = ts(NOW - timedelta(days=max(days_ago - 1, 0)))
            if done_days_ago is not None:
                r.completed_at = ts(NOW - timedelta(days=done_days_ago))
            db.session.add(r)
            db.session.flush()
            return r

        # 待审核
        mkreq("包装线加装扫码追溯", "pending", li, fa, "高", "设备", p1,
              desc="客户要求产品批次可追溯，需在包装线加装扫码枪并对接追溯平台。",
              scene="包装车间出库前扫码登记。", expect="批次追溯覆盖率 100%。",
              days_ago=1)
        mkreq("车间温湿度异常短信告警", "pending", wang, fa, "中", "IT系统", p1,
              days_ago=2)
        # 已驳回
        rj = mkreq("休息室增加自动售货机", "rejected", zhao, fb, "低", "通用",
                   desc="员工建议休息室增加饮料售货机。", days_ago=6)
        rj.reviewed_by, rj.reviewed_at = mgr.id, ts(NOW - timedelta(days=5))
        rj.reject_reason = "不属于数字化需求范畴，请走行政后勤流程。"
        # 需求池（已通过待认领）
        mkreq("设备点检表电子化", "approved", wang, fa, "高", "设备", p1,
              desc="纸质点检表改为平板扫码点检，数据实时上传。",
              scene="设备巡检路线各点位。", expect="点检漏检率降为 0。",
              days_ago=4, reviewed=True)
        mkreq("质检报告自动生成", "approved", zhao, fb, "中", "质量", p2,
              days_ago=3, reviewed=True)
        # 进行中
        r1 = mkreq("生产数据实时采集看板", "in_progress", li, fa, "高", "IT系统", p1,
                   desc="采集注塑机运行参数并在车间大屏实时展示产量、良品率。",
                   scene="注塑车间 12 台设备。", expect="班产量统计耗时从 2h 降到实时。",
                   days_ago=12, deadline_offset=-2, reviewed=True)  # 逾期演示
        r2 = mkreq("物料库存预警小程序", "in_progress", chen, fb, "中", "物料", p2,
                   desc="低于安全库存自动推送预警给采购。", days_ago=9,
                   deadline_offset=10, reviewed=True)
        r3 = mkreq("能耗分项计量接入", "in_progress", wang, fa, "低", "设备", p1,
                   days_ago=7, deadline_offset=20, reviewed=True)
        # 已完成
        mkreq("工单电子化流转", "done", li, fa, "高", "IT系统", p1,
              desc="纸质工单改为系统流转，节点自动提醒。", days_ago=30,
              done_days_ago=3, reviewed=True)
        mkreq("出厂检验报告模板统一", "done", zhao, fb, "中", "质量", p2,
              days_ago=25, done_days_ago=6, reviewed=True)

        def claim(r, leader, others=(), days_ago=10):
            c1 = Claim(req_id=r.id, user_id=leader.id, is_leader=1,
                       status="confirmed", claimed_at=ts(NOW - timedelta(days=days_ago)),
                       confirmed_at=ts(NOW - timedelta(days=days_ago)),
                       confirmed_by=leader.id)
            db.session.add(c1)
            for o in others:
                db.session.add(Claim(
                    req_id=r.id, user_id=o.id, is_leader=0, status="confirmed",
                    claimed_at=ts(NOW - timedelta(days=days_ago - 1)),
                    confirmed_at=ts(NOW - timedelta(days=days_ago - 1)),
                    confirmed_by=leader.id))

        claim(r1, li, [wang], 11)
        claim(r2, chen, [], 8)
        claim(r3, wang, [li], 6)

        def task(r, title, assignee, tag, status, progress, d_offset):
            t = Subtask(req_id=r.id, title=title, assignee_id=assignee.id,
                        role_tag=tag, deliverable="交付物经主认领人验收",
                        deadline=day(d_offset), status=status, progress=progress,
                        created_at=ts(NOW - timedelta(days=5)))
            if status == "done":
                t.done_at = ts(NOW - timedelta(days=1))
            db.session.add(t)

        task(r1, "采集网关选型与采购", wang, "设备", "done", 100, -1)
        task(r1, "数据接入与协议调试", li, "后端", "doing", 60, -3)
        task(r1, "大屏前端页面开发", chen, "前端", "doing", 30, -2)
        task(r1, "现场联调与验收", li, "测试", "todo", 0, 5)
        task(r2, "库存阈值配置页", chen, "后端", "doing", 70, 3)
        task(r2, "预警推送联调", chen, "后端", "todo", 0, 8)
        task(r3, "电表通讯测试", wang, "运维", "doing", 40, 12)

        c1 = Comment(req_id=r1.id, user_id=mgr.id, parent_id=None,
                     content="采集网关到货了吗？逾期两天了，需要催一下采购。",
                     created_at=ts(NOW - timedelta(days=1)))
        db.session.add(c1)
        db.session.flush()
        db.session.add(Comment(req_id=r1.id, user_id=li.id, parent_id=c1.id,
                               content="已到货，周三开始现场安装。",
                               created_at=ts(NOW - timedelta(hours=20))))
        db.session.add(Comment(req_id=r2.id, user_id=chen.id, parent_id=None,
                               content="安全库存阈值我先按近 3 个月均值配置，后续可调。",
                               created_at=ts(NOW - timedelta(days=2))))

        db.session.commit()
        print("演示数据已写入 demo.db")
        print("账号: manager->zhangwei / demo1234, admin->admin / demo1234")


if __name__ == "__main__":
    main()
