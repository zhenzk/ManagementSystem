# -*- coding: utf-8 -*-
"""REQ_MANAGE_COOKIE_SECURE：HTTPS 部署时会话 Cookie 带 Secure。

默认关（内网 HTTP 强制 Secure 会让浏览器不回送 Cookie、登录失效）；
设为 1/true/yes/on 时会话与 remember Cookie 同时开启；无法识别的值
回退默认，不静默改变安全基线；显式 config 传入值优先于环境变量。
"""
from flask import session

from app import create_app
from app.config import env_flag


def _app(**overrides):
    cfg = {
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
        "SECRET_KEY": "t",
    }
    cfg.update(overrides)
    return create_app(cfg)


def test_env_flag_parsing(monkeypatch):
    monkeypatch.delenv("REQ_MANAGE_COOKIE_SECURE", raising=False)
    assert env_flag("REQ_MANAGE_COOKIE_SECURE") is False
    for raw in ("1", "true", "YES", " on "):
        monkeypatch.setenv("REQ_MANAGE_COOKIE_SECURE", raw)
        assert env_flag("REQ_MANAGE_COOKIE_SECURE") is True
    for raw in ("0", "false", "no", "off", "banana", ""):
        monkeypatch.setenv("REQ_MANAGE_COOKIE_SECURE", raw)
        assert env_flag("REQ_MANAGE_COOKIE_SECURE") is False


def test_default_off_for_intranet_http(monkeypatch):
    monkeypatch.delenv("REQ_MANAGE_COOKIE_SECURE", raising=False)
    app = _app()
    assert app.config["SESSION_COOKIE_SECURE"] is False
    assert app.config["REMEMBER_COOKIE_SECURE"] is False


def test_env_on_sets_secure_cookie(monkeypatch):
    monkeypatch.setenv("REQ_MANAGE_COOKIE_SECURE", "1")
    app = _app()

    @app.route("/_cookie_probe")
    def _probe():
        session["probe"] = "1"
        return "ok"

    assert app.config["SESSION_COOKIE_SECURE"] is True
    assert app.config["REMEMBER_COOKIE_SECURE"] is True
    resp = app.test_client().get("/_cookie_probe")
    cookie = resp.headers.get("Set-Cookie", "")
    assert "Secure" in cookie
    assert "HttpOnly" in cookie


def test_explicit_config_wins_over_env(monkeypatch):
    monkeypatch.setenv("REQ_MANAGE_COOKIE_SECURE", "1")
    app = _app(SESSION_COOKIE_SECURE=False)
    assert app.config["SESSION_COOKIE_SECURE"] is False
