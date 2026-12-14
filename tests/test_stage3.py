# -*- coding: utf-8 -*-
"""阶段3（纯内网部分）功能测试：工厂维度报表、BI 大屏、预留 webhook 接口。
隔离内存库，验证事业部推广的多工厂统计与催办预留通道按预期工作。"""
import pytest

from app import create_app
from app.extensions import db
from app.models import Factory, User, Requirement
from app.services import webhook_service as wh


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
        mgr = User(username="mgr", display_name="经理", role="manager",
                   factory_id=fa_id, factory="FA", active=1, created_at="2026-01-01 00:00:00")
        adm = User(username="adm", display_name="管理员", role="admin",
                   factory_id=fa_id, factory="FA", active=1, created_at="2026-01-01 00:00:00")
        for u in (mb, mgr, adm):
            u.set_password("p")
        db.session.add_all([mb, mgr, adm])
        db.session.commit()
    with app.test_client() as c:
        yield c, app


def _login(c, u, p="p"):
    c.post("/login", data={"username": u, "password": p})


def _logout(c):
    c.get("/logout")


def _create_overdue(c, app, title, login="mb", deadline="2020-01-01"):
    _login(c, login)
    c.post("/req/new", data={"title": title, "description": "d",
                             "priority": "中", "category": "通用", "deadline": deadline})
    _logout(c)
    with app.app_context():
        return Requirement.query.filter_by(title=title).order_by(Requirement.id.desc()).first().id


def test_factory_report_manager_sees_all(env):
    c, _ = env
    _login(c, "mgr")
    r = c.get("/reports/factory")
    assert r.status_code == 200
    # 事业部角色应能看到全部工厂（含 FA / FB）
    assert "FA" in r.get_data(as_text=True)
    assert "FB" in r.get_data(as_text=True)
    _logout(c)


def test_factory_report_member_scoped(env):
    c, _ = env
    _login(c, "mb")
    html = c.get("/reports/factory").get_data(as_text=True)
    assert "FA" in html
    # 普通成员不应看到其它工厂
    assert "FB" not in html
    _logout(c)


def test_bi_screen_renders(env):
    c, _ = env
    _login(c, "mgr")
    r = c.get("/bi")
    assert r.status_code == 200
    assert "数据大屏" in r.get_data(as_text=True)
    _logout(c)


def test_webhook_disabled_is_noop(env):
    c, app = env
    # 默认关闭：deliver 必须返回 False 且不抛异常、不发请求
    with app.app_context():
        assert wh.is_enabled() is False
        assert wh.deliver("测试消息") is False


def _fake_public_dns(host, *args, **kwargs):
    # hermetic：不依赖真实 DNS（沙箱/内网 DNS 可能把 example.com
    # 解析到 198.18/15 等非全球地址，被 SSRF 防护正确拦截）。
    import socket
    return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 0))]


def test_webhook_settings_ui_reserved(env, monkeypatch):
    c, app = env
    monkeypatch.setattr(wh.socket, "getaddrinfo", _fake_public_dns)

    def _boom(*args, **kwargs):
        raise OSError("network disabled in tests")

    monkeypatch.setattr(wh.urllib.request, "urlopen", _boom)
    _login(c, "adm")
    html = c.get("/settings").get_data(as_text=True)
    assert "消息推送（预留接口）" in html
    # 保存开启配置（开启后 deliver 因 URL 无效会安全失败，不阻塞）
    r = c.post("/settings", data={
        "allow_register": "1", "register_default_approver": "0",
        "register_auto_approve": "0", "webhook_enabled": "1",
        "webhook_type": "wecom", "webhook_url": "https://example.com/fake",
    })
    assert r.status_code == 302
    with app.app_context():
        assert wh.is_enabled() is True
        # 向无效地址投递应安全返回 False
        assert wh.deliver("测试") is False
    _logout(c)


def test_webhook_ssrf_rejects_non_public_targets():
    # 字面量 IP 不走 DNS：私网/环回/云元数据/CGNAT/文档段与非 http 协议一律拒绝
    for url in (
        "http://127.0.0.1/hook",
        "http://10.0.0.5/hook",
        "http://192.168.1.10/hook",
        "http://169.254.169.254/latest/meta-data/",
        "http://100.64.0.1/hook",
        "http://198.18.0.1/hook",
        "http://[::1]/hook",
        "file:///etc/passwd",
        "gopher://example.com/",
        "https://",
        "",
    ):
        assert wh._is_safe_url(url) is False, url


def test_webhook_ssrf_rejects_mixed_dns_answers(monkeypatch):
    # 域名同时解析到公网+私网（DNS rebinding 形态）必须整体拒绝
    import socket

    def _mixed(host, *args, **kwargs):
        return [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 0)),
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("192.168.1.10", 0)),
        ]

    monkeypatch.setattr(wh.socket, "getaddrinfo", _mixed)
    assert wh._is_safe_url("https://hooks.example.com/x") is False
    monkeypatch.setattr(wh.socket, "getaddrinfo", _fake_public_dns)
    assert wh._is_safe_url("https://hooks.example.com/x") is True


def test_urge_wires_reserved_webhook_safely(env):
    c, app = env
    rid = _create_overdue(c, app, "逾期需求A")
    _login(c, "mgr")
    # 催办应成功（webhook 关闭时仅站内通知，无副作用）
    r = c.post(f"/req/{rid}/urge")
    assert r.status_code in (200, 302)
    with app.app_context():
        req = db.session.get(Requirement, rid)
        assert req.last_reminded_at is not None
    _logout(c)
