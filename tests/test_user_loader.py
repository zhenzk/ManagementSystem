# -*- coding: utf-8 -*-
"""user_loader 守卫：会话 _user_id 非数字时按未登录处理，不 500。"""
from app import create_app


def _app():
    return create_app({
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
        "SECRET_KEY": "t",
    })


def test_tampered_user_id_is_treated_as_logged_out():
    client = _app().test_client()
    with client.session_transaction() as sess:
        sess["_user_id"] = "not-a-number"
    resp = client.get("/")
    assert resp.status_code in (302, 401)
    assert resp.status_code != 500


def test_unknown_numeric_user_id_is_treated_as_logged_out():
    client = _app().test_client()
    with client.session_transaction() as sess:
        sess["_user_id"] = "999999"
    resp = client.get("/")
    assert resp.status_code in (302, 401)
