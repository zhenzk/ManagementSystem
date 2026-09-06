# -*- coding: utf-8 -*-
"""打磨包功能测试：演示数据 / Excel 导入 / 移动看板 / 项目页改版。"""
import io

import pytest
from openpyxl import Workbook, load_workbook

from app import create_app
from app.extensions import db
from app.models import User, Requirement, Project
from app.services import demo_service, import_service as imp


@pytest.fixture
def app():
    app = create_app({
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
    })
    with app.app_context():
        if not User.query.filter_by(username="member").first():
            u = User(username="member", display_name="成员", role="member",
                     active=1, created_at="2026-01-01 00:00:00")
            u.set_password("pwd")
            from app.models import Factory
            f = Factory.query.first()
            if f:
                u.factory_id = f.id
            db.session.add(u)
            db.session.commit()
        yield app


@pytest.fixture
def client(app):
    return app.test_client()


def _users():
    return (User.query.filter_by(username="member").first(),
            User.query.filter_by(username="manager").first())


def _login(client, username, password):
    return client.post("/login", data={"username": username, "password": password},
                       follow_redirects=True)


def _logout(client):
    return client.get("/logout", follow_redirects=True)


# ---------- 演示数据 ----------
def test_demo_seed_idempotent_and_guard(app):
    with app.app_context():
        member, manager = _users()
        ok, msg = demo_service.seed_demo_data()
        assert ok, msg
        ok2, _ = demo_service.seed_demo_data()
        assert not ok2, "重复生成必须被幂等跳过"
        assert Requirement.query.filter_by(title="设备点检电子化看板").first()
        # 真实需求过多时拒绝灌入
        db.session.delete(User.query.filter_by(username=demo_service.DEMO_FLAG_USER).first())
        db.session.commit()
        for i in range(7):
            db.session.add(Requirement(title=f"真实需求{i}", description="x", status="approved",
                                       submitter_id=member.id, created_at="2026-01-01 00:00:00"))
        db.session.commit()
        ok3, _ = demo_service.seed_demo_data()
        assert not ok3, "真实需求 >5 条时必须拒绝"


def test_demo_seed_route_admin_only(client):
    _login(client, "member", "pwd")
    resp = client.post("/admin/seed-demo")
    assert resp.status_code in (302, 403)
    _logout(client)
    _login(client, "manager", "manager123")
    assert client.post("/admin/seed-demo").status_code in (302, 403)


# ---------- Excel 导入 ----------
def _xlsx(rows):
    wb = Workbook()
    ws = wb.active
    ws.append(["标题", "描述", "优先级", "分类", "截止日期", "项目"])
    for r in rows:
        ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    buf.name = "import.xlsx"
    return buf


def test_import_parse_and_create(app):
    with app.app_context():
        member, manager = _users()
        f = _xlsx([
            ("线上巡检打卡", "巡检扫码打卡", "高", "设备管理", "2026-12-31", ""),
            ("", "缺标题行", "中", "", "", ""),
            ("错误优先级行", "x", "紧急", "", "", ""),
            ("错误日期行", "x", "低", "", "2026/13/40", ""),
            ("无项目名的行", "项目不存在兜底", "低", "", "", "不存在项目"),
        ])
        items = imp.parse_workbook(f)
        created, errors, _ = imp.import_requirements(manager, items)
        assert created == 2, "有效行 2 条应入库"
        assert len(errors) == 4, "3 个硬错误 + 1 个项目不存在的软警告"
        assert any("标题为空" in e for e in errors)
        assert any("优先级" in e for e in errors)
        assert any("截止日期" in e for e in errors)
        assert any("不存在" in e for e in errors)
        r = Requirement.query.filter_by(title="线上巡检打卡").first()
        assert r and r.status == "pending" and r.priority == "高"
        assert r.req_no.startswith("REQ-")
        # 项目不存在时按无项目导入
        r2 = Requirement.query.filter_by(title="无项目名的行").first()
        assert r2 and r2.project_id is None


def test_import_template_download(client):
    _login(client, "manager", "manager123")
    resp = client.get("/req/import/template")
    assert resp.status_code == 200
    wb = load_workbook(io.BytesIO(resp.data))
    assert wb.active["A1"].value == "标题"


def test_import_route_permission_and_flow(client):
    _login(client, "member", "pwd")
    assert client.get("/req/import").status_code in (302, 403)
    _logout(client)
    _login(client, "manager", "manager123")
    f = _xlsx([("导入走HTTP", "desc", "中", "", "", "")])
    resp = client.post("/req/import", data={
        "file": (f, "import.xlsx")}, content_type="multipart/form-data",
        follow_redirects=True)
    html = resp.get_data(as_text=True)
    assert "1 行成功" in html
    with client.application.app_context():
        assert Requirement.query.filter_by(title="导入走HTTP").first()


# ---------- 移动看板 ----------
def test_mobile_boards_mine_only(client):
    _login(client, "member", "pwd")
    client.post("/req/new", data={"title": "成员的需求", "description": "d"}, follow_redirects=True)
    resp = client.get("/m/boards")
    assert resp.status_code == 200
    assert "成员的需求" in resp.get_data(as_text=True)


# ---------- 项目页改版 ----------
def test_project_badges_phase_and_search(client):
    with client.application.app_context():
        manager = User.query.filter_by(username="manager").first()
        p = Project(code="PRJ-T-1", name="语义色测试项目", status="active", phase="build",
                    active=1, created_at="2026-01-01 00:00:00", owner_id=manager.id)
        db.session.add(p)
        db.session.commit()
        pid = p.id
    assert client.get("/projects").status_code in (200, 302)
    _login(client, "manager", "manager123")
    html = client.get("/projects").get_data(as_text=True)
    assert "b-pj-active" in html, "项目状态应使用独立语义色徽章"
    assert "开发构建" in html, "阶段应显示中文名"
    html2 = client.get("/projects?q=语义色").get_data(as_text=True)
    assert "语义色测试项目" in html2
    html3 = client.get("/projects?q=不存在的关键字").get_data(as_text=True)
    assert "没有符合条件的项目" in html3
    html4 = client.get(f"/projects?status=active").get_data(as_text=True)
    assert "语义色测试项目" in html4
    # 详情页健康度徽章 + 状态环形图
    html5 = client.get(f"/projects/{pid}").get_data(as_text=True)
    assert "health-badge" in html5 and "status_donut" in html5 or "需求状态分布" in html5


def test_project_status_badge_class_unit(app):
    with app.app_context():
        p_active = Project(name="a", status="active", created_at="x")
        p_paused = Project(name="b", status="paused", created_at="x")
        p_done = Project(name="c", status="done", created_at="x")
        assert p_active.status_badge_class == "b-pj-active"
        assert p_paused.status_badge_class == "b-pj-paused", "暂停不得复用驳回的红色"
        assert p_done.status_badge_class == "b-pj-done"
        assert p_active.phase_name == "规划"
        p_build = Project(name="d", status="active", phase="build", created_at="x")
        assert p_build.phase_name == "开发构建"
