# -*- coding: utf-8 -*-
"""多工厂可见性测试：验证「工厂角色只看本厂 / 事业部角色看全部 / 经理可指定看全部」，
并固化「跨工厂越权 403」这种安全红线，防止回归。"""
import pytest

from app import create_app
from app.extensions import db
from app.models import User, Factory, Requirement, Project, Claim, Subtask
from app.services import requirement_service as rs
from app.services.visibility import visible_factory_ids, can_view_requirement


@pytest.fixture
def env():
    app = create_app({
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
        "SECRET_KEY": "test-secret",
    })
    with app.app_context():
        fa = Factory(name="一汽", code="A", created_at="2026-01-01 00:00:00")
        fb = Factory(name="二厂", code="B", created_at="2026-01-01 00:00:00")
        db.session.add_all([fa, fb])
        db.session.commit()
        fa_id, fb_id = fa.id, fb.id
        ma = User(username="ma", display_name="成员A", role="member",
                  active=1, created_at="x", factory_id=fa_id, factory="一汽", data_scope="factory")
        ma.set_password("p")
        mb = User(username="mb", display_name="成员B", role="member",
                  active=1, created_at="x", factory_id=fb_id, factory="二厂", data_scope="factory")
        mb.set_password("p")
        db.session.add_all([ma, mb])
        db.session.commit()
    yield app, fa_id, fb_id


def _login(c, u, p):
    c.post("/login", data={"username": u, "password": p})


def _logout(c):
    c.get("/logout")


def test_visible_factory_ids_rules(env):
    app, fa_id, fb_id = env
    with app.app_context():
        ma = User.query.filter_by(username="ma").first()
        mb = User.query.filter_by(username="mb").first()
        mgr = User.query.filter_by(username="manager").first()  # 事业部角色
        assert visible_factory_ids(ma) == [fa_id]
        assert visible_factory_ids(mb) == [fb_id]
        assert visible_factory_ids(mgr) is None          # 审核所有项目的经理兼容为看全部


def test_cross_factory_detail_forbidden(env):
    app, fa_id, fb_id = env
    with app.app_context():
        ma = User.query.filter_by(username="ma").first()
        r = rs.create_requirement(ma, {"title": "A厂需求", "priority": "中"})
        rid = r.id
        assert r.factory_id == fa_id
    c = app.test_client()
    _login(c, "mb", "p")
    assert c.get(f"/req/{rid}").status_code == 403            # 二厂成员看不到一厂需求
    _logout(c)
    _login(c, "ma", "p")
    assert c.get(f"/req/{rid}").status_code == 200            # 本厂成员可见


def test_cross_factory_boards_isolated(env):
    app, fa_id, fb_id = env
    with app.app_context():
        ma = User.query.filter_by(username="ma").first()
        rs.create_requirement(ma, {"title": "隔离-A厂需求", "priority": "中"})
    c = app.test_client()
    _login(c, "mb", "p")
    html = c.get("/boards").data.decode()
    assert "隔离-A厂需求" not in html                         # 看板不出现别厂需求
    _logout(c)
    _login(c, "ma", "p")
    assert "隔离-A厂需求" in c.get("/boards").data.decode()


def test_manager_sees_all_factories(env):
    app, fa_id, fb_id = env
    with app.app_context():
        ma = User.query.filter_by(username="ma").first()
        r = rs.create_requirement(ma, {"title": "经理可见-A厂", "priority": "中"})
        rid = r.id
        mgr = User.query.filter_by(username="manager").first()
        mgr.data_scope = "all"
        db.session.commit()
    c = app.test_client()
    _login(c, "manager", "manager123")
    assert c.get(f"/req/{rid}").status_code == 200
    assert "经理可见-A厂" in c.get("/boards").data.decode()


def test_can_see_all_override(env):
    app, fa_id, fb_id = env
    with app.app_context():
        ma = User.query.filter_by(username="ma").first()
        mb = User.query.filter_by(username="mb").first()
        r = rs.create_requirement(ma, {"title": "指定可见-A厂", "priority": "中"})
        rid = r.id
        mb.can_see_all = 1
        db.session.commit()
    c = app.test_client()
    _login(c, "mb", "p")
    assert c.get(f"/req/{rid}").status_code == 200            # 被经理指定后可看全部
    assert "指定可见-A厂" in c.get("/boards").data.decode()


def test_grant_see_all_via_service(env):
    app, fa_id, fb_id = env
    with app.app_context():
        from app.services import user_service
        mb = User.query.filter_by(username="mb").first()
        user_service.toggle_see_all(mb.id, User.query.filter_by(username="admin").first().id)
        assert mb.can_see_all == 1
        mb2 = User.query.filter_by(username="mb").first()
        assert mb2.can_see_all == 1


def test_data_scope_self_project_factory_all(env):
    app, fa_id, fb_id = env
    with app.app_context():
        ma = User.query.filter_by(username="ma").first()
        mb = User.query.filter_by(username="mb").first()
        proj = Project(name="跨厂项目", factory_id=fb_id, active=1, created_at="2026-01-01 00:00:00")
        db.session.add(proj)
        db.session.commit()
        proj.members.append(ma)
        own_req = Requirement(title="本人提交", description="d", priority="中", category="通用",
                              submitter_id=ma.id, factory_id=fa_id, status="pending",
                              created_at="2026-01-01 00:00:00")
        claimed_req = Requirement(title="本人认领", description="d", priority="中", category="通用",
                                  submitter_id=mb.id, factory_id=fb_id, status="in_progress",
                                  created_at="2026-01-01 00:00:00")
        task_req = Requirement(title="本人子任务", description="d", priority="中", category="通用",
                               submitter_id=mb.id, factory_id=fb_id, status="in_progress",
                               created_at="2026-01-01 00:00:00")
        project_req = Requirement(title="归属项目", description="d", priority="中", category="通用",
                                  submitter_id=mb.id, factory_id=fb_id, project_id=proj.id,
                                  status="in_progress", created_at="2026-01-01 00:00:00")
        factory_req = Requirement(title="本工厂", description="d", priority="中", category="通用",
                                  submitter_id=mb.id, factory_id=fa_id, status="in_progress",
                                  created_at="2026-01-01 00:00:00")
        hidden_req = Requirement(title="不可见外厂", description="d", priority="中", category="通用",
                                 submitter_id=mb.id, factory_id=fb_id, status="in_progress",
                                 created_at="2026-01-01 00:00:00")
        db.session.add_all([own_req, claimed_req, task_req, project_req, factory_req, hidden_req])
        db.session.commit()
        db.session.add(Claim(req_id=claimed_req.id, user_id=ma.id, status="confirmed", is_leader=0,
                             claimed_at="2026-01-01 00:00:00"))
        db.session.add(Subtask(req_id=task_req.id, title="任务", assignee_id=ma.id, status="todo",
                               progress=0, created_at="2026-01-01 00:00:00"))
        db.session.commit()

        ma.data_scope = "self"
        db.session.commit()
        assert can_view_requirement(ma, own_req)
        assert can_view_requirement(ma, claimed_req)
        assert can_view_requirement(ma, task_req)
        assert not can_view_requirement(ma, project_req)
        assert not can_view_requirement(ma, factory_req)

        ma.data_scope = "project"
        db.session.commit()
        assert can_view_requirement(ma, project_req)
        assert not can_view_requirement(ma, factory_req)
        assert not can_view_requirement(ma, hidden_req)

        ma.data_scope = "factory"
        db.session.commit()
        assert can_view_requirement(ma, factory_req)
        assert can_view_requirement(ma, project_req)
        assert not can_view_requirement(ma, hidden_req)

        ma.data_scope = "all"
        db.session.commit()
        assert can_view_requirement(ma, hidden_req)
