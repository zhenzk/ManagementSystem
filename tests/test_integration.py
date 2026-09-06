# -*- coding: utf-8 -*-
"""端到端 HTTP 集成测试：走真实请求 -> 视图 -> 服务 -> 数据库 -> 模板。
使用隔离的内存库，验证「经理审批 / 认领 / 子任务 / 完成」全链路可靠。
注意：登录视图在已登录时会短路，因此切换角色前必须先 logout（与真实浏览器一致）。"""
import pytest

from app import create_app
from app.extensions import db
from app.models import User, Requirement, Subtask, Claim


@pytest.fixture
def client():
    app = create_app({
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
        "WTF_CSRF_ENABLED": False,
    })
    with app.app_context():
        if not User.query.filter_by(username="member").first():
            u = User(username="member", display_name="成员", role="member",
                     active=1, created_at="2026-01-01 00:00:00")
            u.set_password("pwd")
            db.session.add(u)
            db.session.commit()
    with app.test_client() as c:
        yield c, app


def _login(c, u, p):
    c.post("/login", data={"username": u, "password": p})


def _logout(c):
    c.get("/logout")


def _state(app, rid):
    with app.app_context():
        return db.session.get(Requirement, rid).status


def _rid(app, title):
    with app.app_context():
        return Requirement.query.filter_by(title=title).first().id


def test_full_approval_workflow(client):
    c, app = client

    _login(c, "member", "pwd")
    c.post("/req/new", data={"title": "集成-审批流", "priority": "高", "description": "d"})
    rid = _rid(app, "集成-审批流")
    assert _state(app, rid) == "pending"

    # 切换为经理前先登出
    _logout(c)
    _login(c, "manager", "manager123")
    c.post(f"/req/{rid}/review", data={"action": "approve"})
    assert _state(app, rid) == "approved"

    # 切换回成员（主认领人）前先登出
    _logout(c)
    _login(c, "member", "pwd")
    c.post(f"/req/{rid}/claim")
    assert _state(app, rid) == "in_progress"
    with app.app_context():
        assert Claim.query.filter_by(req_id=rid, is_leader=1).first() is not None

    c.post(f"/req/{rid}/subtask", data={"title": "子任务A", "role_tag": "后端"})
    with app.app_context():
        sid = Subtask.query.filter_by(req_id=rid).first().id

    # 关键可靠性：有未完成子任务时，标记完成必须被拦截
    c.post(f"/req/{rid}/finish")
    assert _state(app, rid) == "in_progress"
    detail = c.get(f"/req/{rid}").data.decode()
    assert "子任务未完成" in detail

    c.post(f"/subtask/{sid}/update", data={"status": "done", "progress": 100})
    c.post(f"/req/{rid}/finish")
    assert _state(app, rid) == "testing"
    # 自提自领：testing 中的关闭等价于验收，成员关闭被拦截，须经理执行
    c.post(f"/req/{rid}/close")
    assert _state(app, rid) == "testing"
    _logout(c)
    _login(c, "manager", "manager123")
    c.post(f"/req/{rid}/close")
    assert _state(app, rid) == "closed"


def test_reject_requires_reason_via_http(client):
    c, app = client
    _login(c, "member", "pwd")
    c.post("/req/new", data={"title": "集成-驳回", "priority": "中"})
    rid = _rid(app, "集成-驳回")

    _logout(c)
    _login(c, "manager", "manager123")
    c.post(f"/req/{rid}/review", data={"action": "reject", "reason": ""})
    assert _state(app, rid) == "pending"          # 空原因应被拦截
    c.post(f"/req/{rid}/review", data={"action": "reject", "reason": "不符合规范"})
    assert _state(app, rid) == "rejected"          # 填原因才成功
