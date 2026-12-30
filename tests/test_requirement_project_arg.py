# -*- coding: utf-8 -*-
"""需求提报 project_id 守卫：非数字给明确 400，不落笼统 500。"""
from app import create_app
from app.extensions import db
from app.models import Project, Requirement, User


def _app_client():
    app = create_app({
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
        "SECRET_KEY": "t",
    })
    client = app.test_client()
    with app.app_context():
        admin_id = User.query.filter_by(username="admin").first().id
    with client.session_transaction() as sess:
        sess["_user_id"] = str(admin_id)
        sess["_fresh"] = True
    return app, client


def test_malformed_project_id_rejected_not_500():
    app, client = _app_client()
    resp = client.post("/req/new", data={
        "title": "非法项目需求", "project_id": "abc",
    }, follow_redirects=True)
    assert resp.status_code == 200
    assert "所选项目不存在或已停用".encode() in resp.data
    with app.app_context():
        assert Requirement.query.filter_by(title="非法项目需求").first() is None


def test_valid_project_id_still_links_project():
    app, client = _app_client()
    with app.app_context():
        p = Project(name="合法项目", status="planning", active=1,
                    created_at="2026-12-30 00:00:00")
        db.session.add(p)
        db.session.commit()
        pid = p.id
    resp = client.post("/req/new", data={
        "title": "合法项目需求", "project_id": str(pid),
    })
    assert resp.status_code == 302
    with app.app_context():
        r = Requirement.query.filter_by(title="合法项目需求").first()
        assert r is not None
        assert r.project_id == pid
