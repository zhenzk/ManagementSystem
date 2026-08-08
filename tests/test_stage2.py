# -*- coding: utf-8 -*-
"""阶段2 功能测试：需求模板、搜索/筛选、逾期催办、批量授权、移动端提报、操作手册。
隔离内存库，验证事业部推广所需的多维检索与协作推广能力按预期工作。"""
import pytest

from app import create_app
from app.extensions import db
from app.models import Factory, User, Requirement, RequisitionTemplate, Notification


@pytest.fixture
def env():
    app = create_app({
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
        "SECRET_KEY": "test-secret",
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
        mc = User(username="mc", display_name="成员C", role="member",
                  factory_id=fb_id, factory="FB", active=1, created_at="2026-01-01 00:00:00")
        mgr = User(username="mgr", display_name="经理", role="manager",
                   factory_id=fa_id, factory="FA", active=1, created_at="2026-01-01 00:00:00")
        adm = User(username="adm", display_name="管理员", role="admin",
                   factory_id=fa_id, factory="FA", active=1, created_at="2026-01-01 00:00:00")
        for u in (mb, mc, mgr, adm):
            u.set_password("p")
        db.session.add_all([mb, mc, mgr, adm])
        db.session.commit()
    with app.test_client() as c:
        yield c, app


def _login(c, u, p="p"):
    c.post("/login", data={"username": u, "password": p})


def _logout(c):
    c.get("/logout")


def _create(c, app, title, priority="中", category="通用", deadline=None, login="mb"):
    _login(c, login)
    data = {"title": title, "description": "d", "priority": priority, "category": category}
    if deadline:
        data["deadline"] = deadline
    c.post("/req/new", data=data)
    _logout(c)
    with app.app_context():
        return Requirement.query.filter_by(title=title).order_by(Requirement.id.desc()).first().id


def test_template_create_and_prefill(env):
    c, app = env
    _login(c, "mgr")
    c.post("/templates/new", data={"name": "设备异常", "category": "设备",
                                    "title": "XX设备点检异常", "priority": "高"})
    with app.app_context():
        t = RequisitionTemplate.query.filter_by(name="设备异常").first()
        assert t and t.category == "设备"
        tid = t.id
    # 成员用模板预填（GET 表单应带入模板标题）
    _logout(c); _login(c, "mb")
    html = c.get(f"/req/new?tpl={tid}").data.decode()
    assert "XX设备点检异常" in html
    # 用模板内容提交，需求分类应被带入
    c.post("/req/new", data={"title": "真实提交", "category": "设备", "priority": "高"})
    with app.app_context():
        r = Requirement.query.filter_by(title="真实提交").first()
        assert r and r.category == "设备"


def test_member_cannot_manage_templates(env):
    c, app = env
    _login(c, "mb")
    assert c.get("/templates/new").status_code == 403


def test_search_and_filter(env):
    c, app = env
    _create(c, app, "设备需求A", priority="高", category="设备", login="mb")
    _create(c, app, "质量需求B", priority="低", category="质量", login="mc")
    _login(c, "mgr")  # 经理看全部
    # 看板卡片标题的特定标记（通知栏也会出现标题，需用卡片标记区分）
    card = lambda t: f'"></span><span class="req-title-text">{t}</span>'
    # 按优先级筛选
    html = c.get("/boards?priority=高").data.decode()
    assert card("设备需求A") in html and card("质量需求B") not in html
    # 按分类筛选
    html = c.get("/boards?category=质量").data.decode()
    assert card("质量需求B") in html and card("设备需求A") not in html


def test_factory_filter_only_for_business_role(env):
    c, app = env
    _create(c, app, "FA需求", category="通用", login="mb")
    _create(c, app, "FB需求", category="通用", login="mc")
    with app.app_context():
        fb_id = Factory.query.filter_by(name="FB").first().id
    card = lambda t: f'"></span><span class="req-title-text">{t}</span>'
    # 成员只能看本厂，传 factory_id 无效
    _login(c, "mb")
    html = c.get(f"/boards?factory_id={fb_id}").data.decode()
    assert card("FA需求") in html and card("FB需求") not in html
    # 经理可按工厂筛选
    _logout(c); _login(c, "mgr")
    html = c.get(f"/boards?factory_id={fb_id}").data.decode()
    assert card("FB需求") in html and card("FA需求") not in html


def test_overdue_urge_notifies(env):
    c, app = env
    rid = _create(c, app, "逾期需求", deadline="2020-01-01", login="mb")
    # 经理审核通过 -> 进入需求池（即逾期：未完结且已过期望日期）
    _login(c, "mgr")
    c.post(f"/req/{rid}/review", data={"action": "approve"})
    c.post(f"/req/{rid}/urge")
    with app.app_context():
        n = Notification.query.filter_by(action="逾期催办").first()
        assert n is not None
        # 提交人应收到催办
        mb = User.query.filter_by(username="mb").first()
        assert Notification.query.filter_by(user_id=mb.id, action="逾期催办").count() == 1
    # 成员不能催办
    _logout(c); _login(c, "mb")
    assert c.post(f"/req/{rid}/urge").status_code == 403


def test_batch_see_all(env):
    c, app = env
    _login(c, "mgr")
    with app.app_context():
        mb_id = User.query.filter_by(username="mb").first().id
    c.post("/users/batch_seeall", data={"uids": [mb_id], "action": "enable"})
    with app.app_context():
        assert db.session.get(User, mb_id).can_see_all == 1
    c.post("/users/batch_seeall", data={"uids": [mb_id], "action": "disable"})
    with app.app_context():
        assert db.session.get(User, mb_id).can_see_all == 0
    # 成员不能访问用户管理
    _logout(c); _login(c, "mb")
    assert c.get("/users").status_code == 403
    # 成员不能访问用户管理
    _logout(c); _login(c, "mb")
    assert c.get("/users").status_code == 403


def test_mobile_new_and_help(env):
    c, app = env
    _login(c, "mb")
    html = c.get("/m/new").data.decode()
    assert "现场快速提报" in html
    c.post("/m/new", data={"title": "手机提报", "category": "设备", "priority": "中"})
    with app.app_context():
        assert Requirement.query.filter_by(title="手机提报").first() is not None
    # 使用引导：仪表盘应渲染引导卡（取代原操作手册）
    html = c.get("/").data.decode()
    assert 'id="guide"' in html
    assert "使用引导" in html
