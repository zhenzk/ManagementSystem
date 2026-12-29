# -*- coding: utf-8 -*-
"""新建项目 factory_id 守卫：非数字按未选工厂处理，不 500。

与同一表单 owner_id 的 isdigit 守卫口径一致；合法数字工厂仍正常关联。
"""
from app import create_app
from app.extensions import db
from app.models import Factory, Project, User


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


def test_malformed_factory_id_creates_project_without_factory():
    app, client = _app_client()
    resp = client.post("/projects", data={
        "name": "非法工厂项目", "factory_id": "abc",
    })
    assert resp.status_code == 302
    with app.app_context():
        p = Project.query.filter_by(name="非法工厂项目").first()
        assert p is not None
        assert p.factory_id is None


def test_valid_factory_id_still_links_factory():
    app, client = _app_client()
    with app.app_context():
        f = Factory(name="测试工厂", code="TF", created_at="2026-12-29 00:00:00")
        db.session.add(f)
        db.session.commit()
        fid = f.id
    resp = client.post("/projects", data={
        "name": "合法工厂项目", "factory_id": str(fid),
    })
    assert resp.status_code == 302
    with app.app_context():
        p = Project.query.filter_by(name="合法工厂项目").first()
        assert p is not None
        assert p.factory_id == fid
