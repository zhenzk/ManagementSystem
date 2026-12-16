# -*- coding: utf-8 -*-
"""安全响应头基线测试。

所有响应（含登录页、健康检查、404）都应带 nosniff / SAMEORIGIN /
Referrer-Policy / Permissions-Policy；视图显式设置的同名头不被覆盖。
"""
from flask import Response

from app import create_app


def _app():
    return create_app({
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
        "SECRET_KEY": "t",
    })


def _assert_baseline(resp):
    assert resp.headers.get("X-Content-Type-Options") == "nosniff"
    assert resp.headers.get("X-Frame-Options") == "SAMEORIGIN"
    assert resp.headers.get("Referrer-Policy") == "same-origin"
    assert resp.headers.get("Permissions-Policy") == \
        "camera=(), microphone=(), geolocation=()"


def test_headers_on_login_and_healthz():
    c = _app().test_client()
    _assert_baseline(c.get("/login"))
    _assert_baseline(c.get("/healthz"))


def test_headers_on_404():
    c = _app().test_client()
    resp = c.get("/no-such-page-xyz")
    assert resp.status_code == 404
    _assert_baseline(resp)


def test_explicit_header_not_overridden():
    app = _app()

    @app.route("/_hdr_probe")
    def _probe():
        return Response("ok", headers={"X-Frame-Options": "DENY"})

    resp = app.test_client().get("/_hdr_probe")
    assert resp.headers.get("X-Frame-Options") == "DENY"
    assert resp.headers.get("X-Content-Type-Options") == "nosniff"
