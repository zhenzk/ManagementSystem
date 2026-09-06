# -*- coding: utf-8 -*-
"""排期总览板：分组（已排/待排）、条形定位、页面渲染与就地排期回跳。"""
import pytest

from app import create_app
from app.extensions import db
from app.models import User
from app.services import requirement_service as rs
from app.services import schedule_service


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


def test_schedule_grouping_and_bar_position(ctx):
    member, manager = _users()
    r1 = rs.create_requirement(member, {"title": "已排期需求"})
    rs.review(r1, manager, "approve")
    rs.update_schedule(r1, manager, _dated(-10), _dated(10))  # 开始早于窗口 → 左缘裁剪

    r2 = rs.create_requirement(member, {"title": "待排期需求"})
    rs.review(r2, manager, "approve")

    r3 = rs.create_requirement(member, {"title": "窗口外需求"})
    rs.review(r3, manager, "approve")
    rs.update_schedule(r3, manager, _dated(-60), _dated(-40))  # 窗口开始前已结束

    data = schedule_service.schedule_data(manager, weeks=8)
    by_title = {it["r"].title: it for it in data["scheduled"]}
    assert "已排期需求" in by_title
    bar = by_title["已排期需求"]
    assert bar["left"] == 0, "开始于窗口前应裁剪到窗口左缘"
    assert 0 < bar["width"] < 100
    assert bar["clipped"] == "start"
    # 窗口外需求归入 scheduled 但标注 out，不落入待排期
    assert by_title["窗口外需求"]["clipped"] == "out"
    # 待排期：已通过但无计划日期
    assert [it["r"].title for it in data["unscheduled"]] == ["待排期需求"]
    # 排期后进入 scheduled
    rs.update_schedule(r2, manager, _dated(1), _dated(5))
    data2 = schedule_service.schedule_data(manager, weeks=8)
    assert [it["r"].title for it in data2["unscheduled"]] == []
    in_board = {it["r"].title for it in data2["scheduled"]}
    assert "待排期需求" in in_board


def test_schedule_board_page_and_inline_flow(client):
    _login(client, "member", "pwd")
    client.post("/req/new", data={"title": "排期板需求", "description": "d"}, follow_redirects=True)
    with client.application.app_context():
        from app.models import Requirement
        rid = Requirement.query.filter_by(title="排期板需求").first().id
    # 成员无审批/排期权限但可看板
    assert client.get("/schedule").status_code == 200

    _logout(client)
    _login(client, "manager", "manager123")
    # 成员提交的需求默认 pending，不进排期板（仅 approved 之后的状态）
    # 注意通知铃铛可能含标题，改查待排期计数
    html = client.get("/schedule").get_data(as_text=True)
    assert "待排期（0）" in html
    # 经理审核通过 → 出现在待排期
    client.post(f"/req/{rid}/review", data={"action": "approve"})
    html = client.get("/schedule").get_data(as_text=True)
    assert "排期板需求" in html and "待排期（1）" in html
    # 就地排期（next 回跳排期板）
    resp = client.post(f"/req/{rid}/schedule", data={
        "planned_start": _dated(1), "planned_end": _dated(4),
        "next": "/schedule"}, follow_redirects=True)
    assert resp.request.path == "/schedule"
    assert "已排期（1）" in resp.get_data(as_text=True)


def _login(client, username, password):
    return client.post("/login", data={"username": username, "password": password},
                       follow_redirects=True)


def _logout(client):
    return client.get("/logout", follow_redirects=True)
