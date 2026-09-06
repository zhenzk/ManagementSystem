# -*- coding: utf-8 -*-
"""负载视图 / 移动审批 / 周报 的测试。"""
import pytest

from app import create_app
from app.extensions import db
from app.models import User
from app.services import requirement_service as rs
from app.services import workload_service
from scripts.weekly_report import build_report


@pytest.fixture
def app():
    app = create_app({
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
    })
    with app.app_context():
        if not User.query.filter_by(username="member").first():
            u = User(username="member", display_name="成员", role="member",
                     active=1, created_at="2026-01-01 00:00:00")
            u.set_password("pwd")
            db.session.add(u)
            db.session.commit()
    yield app


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def ctx(app):
    with app.app_context():
        yield


def _users():
    return (User.query.filter_by(username="member").first(),
            User.query.filter_by(username="manager").first())


def _dated(offset_days):
    from datetime import date, timedelta
    return (date.today() + timedelta(days=offset_days)).isoformat()


def _monday_plus(offset_days):
    """相对「本周一」偏移，避免周末跑测试时相对日落在别的周。"""
    from datetime import date, timedelta
    monday = date.today() - timedelta(days=date.today().weekday())
    return (monday + timedelta(days=offset_days)).isoformat()


def test_workload_aggregates_by_week(ctx):
    member, manager = _users()
    r = rs.create_requirement(member, {"title": "负载需求"})
    rs.review(r, manager, "approve")
    rs.assign(r, manager, member.id)  # 指派 → member 主认领 + in_progress
    rs.add_subtask(r, member, "本周截止任务", assignee_id=member.id,
                   estimate_hours=10, deadline=_monday_plus(1))
    rs.add_subtask(r, member, "下周截止任务", assignee_id=member.id,
                   estimate_hours=20, deadline=_monday_plus(8))

    data = workload_service.workload_data(manager, weeks=4)
    row = next(x for x in data["rows"] if x["user"].id == member.id)
    assert row["cells"][0]["count"] == 1 and row["cells"][0]["hours"] == 10
    assert row["cells"][1]["count"] == 1 and row["cells"][1]["hours"] == 20
    assert row["total_hours"] == 30
    assert row["doing_reqs"] == 1, "名下未完结需求应计 1"

    # 完成后不再计入负载
    rs.update_subtask(r.subtasks[0], member, "done", 100)
    data2 = workload_service.workload_data(manager, weeks=4)
    row2 = next(x for x in data2["rows"] if x["user"].id == member.id)
    assert row2["cells"][0]["count"] == 0


def test_workload_overdue_counted(ctx):
    member, manager = _users()
    r = rs.create_requirement(member, {"title": "逾期负载需求"})
    rs.review(r, manager, "approve")
    rs.claim(r, member)
    rs.add_subtask(r, member, "已过期任务", assignee_id=member.id,
                   estimate_hours=5, deadline=_dated(-3))
    data = workload_service.workload_data(manager, weeks=4)
    row = next(x for x in data["rows"] if x["user"].id == member.id)
    assert row["overdue"] == 1


def test_workload_page_renders(client):
    _login(client, "manager", "manager123")
    resp = client.get("/workload")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert "人员负载视图" in html and "名下需求" in html


def test_mobile_approve_page_and_permission(client):
    # 成员无权访问
    _login(client, "member", "pwd")
    assert client.get("/m/approve").status_code in (302, 403)
    # 成员提交一条需求
    client.post("/req/new", data={"title": "移动审批需求", "description": "d"},
                follow_redirects=True)
    with client.application.app_context():
        from app.models import Requirement
        rid = Requirement.query.filter_by(title="移动审批需求").first().id
    # 经理可见待审列表
    _logout(client)
    _login(client, "manager", "manager123")
    resp = client.get("/m/approve")
    assert resp.status_code == 200
    assert "移动审批需求" in resp.get_data(as_text=True)
    # 审批通过后从待审列表消失（注意通知铃铛里可能仍含标题，须查列表计数）
    client.post(f"/req/{rid}/review", data={"action": "approve"})
    assert "待我审批（0）" in client.get("/m/approve").get_data(as_text=True)


def test_weekly_report_build(ctx):
    """周报统计上一自然周：把测试数据的创建/完成时间回拨 7 天落入上周窗口。"""
    from datetime import datetime, timedelta
    member, manager = _users()
    r = rs.create_requirement(member, {"title": "周报需求"})
    last_week = (datetime.now() - timedelta(days=7)).strftime("%Y-%m-%d %H:%M:%S")
    r.created_at = last_week
    db.session.commit()
    # 驳回 → 重提 → 通过（走一遍完整审核链）
    rs.review(r, manager, "reject", reason="补充")
    rs.resubmit(r, member, {"title": "周报需求", "description": "补充后"})
    rs.review(r, manager, "approve")
    rs.claim(r, member)
    rs.add_subtask(r, member, "已完成任务", assignee_id=member.id, estimate_hours=4)
    rs.update_subtask(r.subtasks[0], member, "done", 100, estimate_hours=4)
    r.subtasks[0].done_at = last_week
    db.session.commit()
    text = build_report()
    assert "需求周报" in text
    assert "新增 1" in text
    assert "成员：1 项 / 4.0h" in text, "成员完成子任务排行应计入上周完成的任务"


# ---------- helpers ----------
def _login(client, username, password):
    return client.post("/login", data={"username": username, "password": password},
                       follow_redirects=True)


def _logout(client):
    return client.get("/logout", follow_redirects=True)
