# -*- coding: utf-8 -*-
"""用户管理补全功能测试：改角色 / 编辑资料 / 删除角色标签 / 权限边界。
隔离内存库。"""
import pytest

from app import create_app
from app.extensions import db
from app.models import Factory, User, RoleTag
from app.services import user_service


@pytest.fixture
def env():
    app = create_app({
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
        "SECRET_KEY": "test-secret",
        "WTF_CSRF_ENABLED": False,
    })
    with app.app_context():
        fa = Factory(name="FA", code="FA", created_at="2026-01-01 00:00:00")
        fb = Factory(name="FB", code="FB", created_at="2026-01-01 00:00:00")
        db.session.add_all([fa, fb])
        db.session.commit()
        fa_id, fb_id = fa.id, fb.id
        mb = User(username="mb", display_name="成员B", role="member",
                  factory_id=fa_id, factory="FA", active=1, created_at="2026-01-01 00:00:00")
        mc = User(username="mc", display_name="成员C", role="member",
                  factory_id=fb_id, factory="FB", active=1, created_at="2026-01-01 00:00:00")
        mgr = User(username="mgr", display_name="经理", role="manager",
                   factory_id=fa_id, factory="FA", active=1, created_at="2026-01-01 00:00:00")
        adm = User(username="adm", display_name="管理员", role="admin",
                   factory_id=fa_id, factory="FA", active=1, created_at="2026-01-01 00:00:00")
        for u in (mb, mc, mgr, adm):
            u.set_password("p")
        db.session.add_all([mb, mc, mgr, adm])
        db.session.commit()
    with app.test_client() as c:
        yield c, app


def _login(c, u, p="p"):
    c.post("/login", data={"username": u, "password": p})


def test_member_cannot_access_users(env):
    c, app = env
    _login(c, "mb")
    assert c.get("/users").status_code == 403


def test_admin_can_view_users_page(env):
    c, app = env
    _login(c, "adm")
    r = c.get("/users")
    assert r.status_code == 200
    # 页面应含用户表格与角色标签区（确保 RoleTag 等导入无误）
    assert "全部用户" in r.get_data(as_text=True)
    assert "角色标签" in r.get_data(as_text=True)


def test_admin_change_role(env):
    c, app = env
    _login(c, "adm")
    with app.app_context():
        mb = User.query.filter_by(username="mb").first()
        mb_id = mb.id
    r = c.post(f"/users/{mb_id}/role", data={"role": "manager"})
    assert r.status_code == 302
    with app.app_context():
        assert db.session.get(User, mb_id).role == "manager"


def test_admin_cannot_change_own_role(env):
    c, app = env
    _login(c, "adm")
    with app.app_context():
        adm = User.query.filter_by(username="adm").first()
        adm_id = adm.id
    r = c.post(f"/users/{adm_id}/role", data={"role": "member"})
    assert r.status_code == 302
    with app.app_context():
        # 不能修改自己，角色保持不变
        assert db.session.get(User, adm_id).role == "admin"


def test_manager_cannot_change_role(env):
    c, app = env
    _login(c, "mgr")
    with app.app_context():
        mb = User.query.filter_by(username="mb").first()
        mb_id = mb.id
    # 改角色仅管理员可操作
    assert c.post(f"/users/{mb_id}/role", data={"role": "manager"}).status_code == 403


def test_admin_edit_user(env):
    c, app = env
    _login(c, "adm")
    with app.app_context():
        mb = User.query.filter_by(username="mb").first()
        mb_id = mb.id
    # GET 编辑页
    assert c.get(f"/users/{mb_id}/edit").status_code == 200
    r = c.post(f"/users/{mb_id}/edit", data={"display_name": "新名字", "job_role": "前端"})
    assert r.status_code == 302
    with app.app_context():
        u = db.session.get(User, mb_id)
        assert u.display_name == "新名字"
        assert u.job_role == "前端"


def test_admin_delete_role_tag(env):
    c, app = env
    _login(c, "adm")
    with app.app_context():
        tag = user_service.add_role_tag("测试标签")
        tid = tag.id
    r = c.post(f"/roles/{tid}/delete")
    assert r.status_code == 302
    with app.app_context():
        assert db.session.get(RoleTag, tid) is None


def test_manager_can_delete_role_tag(env):
    c, app = env
    _login(c, "mgr")
    with app.app_context():
        tag = user_service.add_role_tag("经理可删")
        tid = tag.id
    assert c.post(f"/roles/{tid}/delete").status_code == 302
    with app.app_context():
        assert db.session.get(RoleTag, tid) is None
