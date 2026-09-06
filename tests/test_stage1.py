# -*- coding: utf-8 -*-
"""阶段1 功能测试：评论、附件、撤回/软删、密码锁定与自助找回。
隔离内存库，验证协作与可靠性能力按预期工作。"""
import io
import pytest

from app import create_app
from app.extensions import db
from app.models import Factory, User, Requirement, Comment, Attachment
from app.services import auth_service


@pytest.fixture
def env():
    app = create_app({
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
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
        ma = User(username="ma", display_name="成员A", role="member",
                  factory_id=fa_id, factory="FA", active=1, created_at="2026-01-01 00:00:00")
        mc = User(username="mc", display_name="成员C", role="member",
                  factory_id=fb_id, factory="FB", active=1, created_at="2026-01-01 00:00:00")
        for u in (mb, ma, mc):
            u.set_password("p")
        db.session.add_all([mb, ma, mc])
        db.session.commit()
    with app.test_client() as c:
        yield c, app


def _login(c, u, p="p"):
    c.post("/login", data={"username": u, "password": p})


def _logout(c):
    c.get("/logout")


def _create_req(c, app, title="需求标题X"):
    c.post("/req/new", data={"title": title, "description": "d", "priority": "中"})
    with app.app_context():
        return Requirement.query.filter_by(title=title).order_by(Requirement.id.desc()).first().id


def test_comment_flow(env):
    c, app = env
    _login(c, "mb")
    rid = _create_req(c, app)
    c.post(f"/req/{rid}/comment", data={"content": "第一条评论"})
    with app.app_context():
        assert Comment.query.filter_by(req_id=rid).count() == 1
        cid = Comment.query.filter_by(req_id=rid).first().id
    c.post(f"/req/{rid}/comment", data={"content": "回复", "parent_id": str(cid)})
    with app.app_context():
        assert Comment.query.filter_by(req_id=rid).count() == 2
    # 跨厂用户无法删除（被可见性拦截，评论仍在）
    _logout(c); _login(c, "mc")
    c.post(f"/req/{rid}/comment/{cid}/delete")
    with app.app_context():
        assert db.session.get(Comment, cid) is not None
    # 本人可删
    _logout(c); _login(c, "mb")
    c.post(f"/req/{rid}/comment/{cid}/delete")
    with app.app_context():
        assert db.session.get(Comment, cid) is None


def test_attachment_flow(env):
    c, app = env
    _login(c, "mb")
    rid = _create_req(c, app)
    c.post(f"/req/{rid}/attachment",
           data={"file": (io.BytesIO(b"hello attachment"), "a.txt")},
           content_type="multipart/form-data")
    with app.app_context():
        assert Attachment.query.filter_by(req_id=rid).count() == 1
        aid = Attachment.query.filter_by(req_id=rid).first().id
    assert c.get(f"/attachment/{aid}/download").status_code == 200
    c.post(f"/attachment/{aid}/delete")
    with app.app_context():
        assert db.session.get(Attachment, aid) is None
    assert c.get(f"/attachment/{aid}/download").status_code == 404


def test_withdraw_soft_delete_restore(env):
    c, app = env
    _login(c, "mb")
    rid = _create_req(c, app)
    c.post(f"/req/{rid}/withdraw")
    with app.app_context():
        assert db.session.get(Requirement, rid).withdrawn == 1
    assert "需求标题X" not in c.get("/boards").data.decode()
    c.post(f"/req/{rid}/delete")
    with app.app_context():
        assert db.session.get(Requirement, rid).is_deleted == 1
    assert c.get(f"/req/{rid}").status_code == 404
    # 管理员回收站可见并恢复
    _logout(c); _login(c, "admin", "admin123")
    assert "需求标题X" in c.get("/recycle").data.decode()
    c.post(f"/req/{rid}/restore")
    with app.app_context():
        assert db.session.get(Requirement, rid).is_deleted == 0


def test_login_lock_after_failures(env):
    c, app = env
    with app.app_context():
        for _ in range(5):
            res = auth_service.login_attempt("mb", "wrong")
        assert res["reason"] == "locked"
        # 锁定后即使密码正确也被拒
        assert auth_service.login_attempt("mb", "p")["reason"] == "locked"


def test_force_reset_redirect(env):
    c, app = env
    with app.app_context():
        fid = Factory.query.first().id
        u = User(username="fu", display_name="F", role="member", factory_id=fid,
                 factory="FA", active=1, force_reset=1, created_at="2026-01-01 00:00:00")
        u.set_password("p")
        db.session.add(u)
        db.session.commit()
    r = c.post("/login", data={"username": "fu", "password": "p"})
    assert "/change_password" in r.headers.get("Location", "")
    c.post("/change_password", data={"old_password": "p", "new_password": "newpwd1"})
    with app.app_context():
        assert User.query.filter_by(username="fu").first().force_reset == 0


def test_security_recovery(env):
    c, app = env
    with app.app_context():
        u = User.query.filter_by(username="mb").first()
        u.security_question = "你的工号后四位？"
        u.security_answer = "1234"
        db.session.commit()
    r = c.post("/forgot_password?step=ask", data={"username": "mb"})
    assert "/forgot_password?step=answer" in r.headers.get("Location", "")
    c.post("/forgot_password?step=answer", data={"username": "mb", "answer": "1234"})
    with app.app_context():
        assert User.query.filter_by(username="mb").first().force_reset == 1
    r2 = c.post("/login", data={"username": "mb", "password": "123456"})
    assert "/change_password" in r2.headers.get("Location", "")
