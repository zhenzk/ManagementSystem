# -*- coding: utf-8 -*-
"""指派/转移主认领人 ID 守卫：非数字给明确 400，不落笼统 500。"""
from app import create_app
from app.extensions import db
from app.models import Requirement, User


def _app_client():
    app = create_app({
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
        "SECRET_KEY": "t",
    })
    client = app.test_client()
    with app.app_context():
        admin_id = User.query.filter_by(username="admin").first().id
        r = Requirement(title="待指派需求", description="d", status="approved",
                        submitter_id=admin_id, created_at="2026-12-31 00:00:00")
        db.session.add(r)
        db.session.commit()
        rid = r.id
    with client.session_transaction() as sess:
        sess["_user_id"] = str(admin_id)
        sess["_fresh"] = True
    return app, client, rid, admin_id


def test_malformed_assignee_id_rejected_not_500():
    app, client, rid, _ = _app_client()
    resp = client.post(f"/req/{rid}/assign", data={"assignee_id": "abc"},
                       follow_redirects=True)
    assert resp.status_code == 200
    assert "被指派人不存在或已停用".encode() in resp.data
    with app.app_context():
        assert db.session.get(Requirement, rid).assignee_id is None


def test_malformed_new_leader_id_rejected_not_500():
    app, client, rid, _ = _app_client()
    resp = client.post(f"/req/{rid}/transfer_leader",
                       data={"new_leader_id": "xyz"}, follow_redirects=True)
    assert resp.status_code == 200
    assert "新主认领人不存在或已停用".encode() in resp.data


def test_valid_assignee_id_still_assigns():
    app, client, rid, admin_id = _app_client()
    resp = client.post(f"/req/{rid}/assign",
                       data={"assignee_id": str(admin_id)},
                       follow_redirects=True)
    assert resp.status_code == 200
    with app.app_context():
        assert db.session.get(Requirement, rid).assignee_id == admin_id
