# -*- coding: utf-8 -*-
"""健康检查 /healthz：正常 200 JSON，数据库故障 503 JSON 不泄细节。"""
from unittest import mock

from app import create_app
from app.extensions import db


def _app():
    return create_app({
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
        "SECRET_KEY": "t",
    })


def test_healthz_ok_no_store():
    resp = _app().test_client().get("/healthz")
    assert resp.status_code == 200
    assert resp.get_json() == {"status": "ok"}
    assert resp.headers.get("Cache-Control") == "no-store"


def test_healthz_db_down_returns_503_json_without_details():
    app = _app()
    with app.app_context():
        with mock.patch.object(
            db.session, "execute",
            side_effect=RuntimeError("connect failed: secret-host"),
        ):
            resp = app.test_client().get("/healthz")
    assert resp.status_code == 503
    assert resp.get_json() == {"status": "error"}
    assert "secret-host" not in resp.get_data(as_text=True)
    assert resp.headers.get("Cache-Control") == "no-store"
