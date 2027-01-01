# -*- coding: utf-8 -*-
"""评论回复 parent_id 守卫：非数字给明确提示，不闪英文 int 报错。"""
from app import create_app
from app.extensions import db
from app.models import Comment, Requirement, User


def _app_client():
    app = create_app({
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
        "SECRET_KEY": "t",
    })
    client = app.test_client()
    with app.app_context():
        admin_id = User.query.filter_by(username="admin").first().id
        r = Requirement(title="待评论需求", description="d", status="approved",
                        submitter_id=admin_id, created_at="2027-01-01 00:00:00")
        db.session.add(r)
        db.session.commit()
        rid = r.id
    with client.session_transaction() as sess:
        sess["_user_id"] = str(admin_id)
        sess["_fresh"] = True
    return app, client, rid


def test_malformed_parent_id_clear_message():
    app, client, rid = _app_client()
    resp = client.post(f"/req/{rid}/comment",
                       data={"content": "回复", "parent_id": "abc"},
                       follow_redirects=True)
    assert resp.status_code == 200
    assert "回复的评论不存在".encode() in resp.data
    assert b"invalid literal" not in resp.data
    with app.app_context():
        assert Comment.query.filter_by(req_id=rid).count() == 0


def test_valid_parent_id_still_replies():
    app, client, rid = _app_client()
    client.post(f"/req/{rid}/comment", data={"content": "主评论"})
    with app.app_context():
        cid = Comment.query.filter_by(req_id=rid).first().id
    resp = client.post(f"/req/{rid}/comment",
                       data={"content": "回复", "parent_id": str(cid)},
                       follow_redirects=True)
    assert resp.status_code == 200
    with app.app_context():
        reply = Comment.query.filter_by(req_id=rid, parent_id=cid).first()
        assert reply is not None and reply.content == "回复"
