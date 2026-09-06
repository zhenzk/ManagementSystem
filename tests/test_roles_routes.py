# -*- coding: utf-8 -*-
"""角色权限与路由功能测试（软件测试）：
- 三层角色的页面可见性（RBAC 现状验证）
- 报表导航高亮修复（点工厂报表不应高亮进度报表）
- 使用引导引导卡渲染
隔离内存库，不依赖外部 PG。"""
import re

import pytest

from app import create_app
from app.extensions import db
from app.models import Factory, User, Requirement, Project, ProjectMilestone, Subtask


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


def _nav_active(html, href):
    """判断某 nav-link 是否在渲染结果中带 active 类。"""
    m = re.search(r'<a class="nav-link([^"]*)" href="' + re.escape(href) + r'">', html)
    if not m:
        return None
    return "active" in m.group(1)


# --------------------------------------------------------------------------- #
# 1. 成员（普通成员）页面可见性
# --------------------------------------------------------------------------- #
def test_member_access_control(env):
    c, _ = env
    _login(c, "mb")
    # 成员可访问
    for path in ("/", "/boards", "/reports", "/reports/factory", "/bi", "/m/new"):
        assert c.get(path).status_code == 200, path
    # 成员被拦截的管理页
    for path in ("/users", "/projects", "/logs", "/recycle", "/settings", "/factories"):
        assert c.get(path).status_code == 403, path
    # 操作手册已移除
    assert c.get("/help").status_code == 404


# --------------------------------------------------------------------------- #
# 2. 经理（审核所有项目）页面可见性
# --------------------------------------------------------------------------- #
def test_manager_access_control(env):
    c, _ = env
    _login(c, "mgr")
    # 经理可见
    for path in ("/", "/boards", "/reports", "/reports/factory", "/bi",
                 "/users", "/projects", "/logs", "/recycle"):
        assert c.get(path).status_code == 200, path
    # 经理不可见 admin 专属
    for path in ("/settings", "/factories"):
        assert c.get(path).status_code == 403, path


# --------------------------------------------------------------------------- #
# 3. 管理员页面可见性（全部可访问）
# --------------------------------------------------------------------------- #
def test_admin_access_control(env):
    c, _ = env
    _login(c, "adm")
    for path in ("/", "/boards", "/reports", "/reports/factory", "/bi",
                 "/users", "/projects", "/logs", "/recycle", "/settings", "/factories"):
        assert c.get(path).status_code == 200, path


# --------------------------------------------------------------------------- #
# 4. 仅审核指派项目的经理看不到「项目管理」
# --------------------------------------------------------------------------- #
def test_assigned_manager_can_view_directory_but_not_manage(env):
    c, app = env
    with app.app_context():
        from app.models import User, Project
        u = User.query.filter_by(username="mgr").first()
        u.manager_scope = "assigned"
        db.session.commit()
        uid = u.id
        # 创建一个其他经理负责的项目，用于验证「仅指派」经理无管理权限
        p = Project(name="其他项目", description="", active=1, created_at="2026-01-01 00:00:00")
        db.session.add(p)
        db.session.commit()
        pid = p.id
    _login(c, "mgr")
    # 仅审核指派项目的经理可查看项目目录（自 v6 起对所有经理开放）
    assert c.get("/projects").status_code == 200
    # 但对非自己负责的项目无管理权限（启停被拒）
    assert c.post(f"/projects/{pid}/toggle").status_code == 403
    # 创建项目后自动成为负责经理，可管理自己创建的项目
    c.post("/projects", data={"name": "我的项目"})
    with app.app_context():
        from app.models.project import project_managers
        p2 = Project.query.filter_by(name="我的项目").first()
        assert p2 is not None
        mgr_ids = {r.manager_id for r in db.session.query(project_managers).filter_by(project_id=p2.id).all()}
        assert uid in mgr_ids
    # 仍可见日志/回收站
    assert c.get("/logs").status_code == 200
    assert c.get("/recycle").status_code == 200


# --------------------------------------------------------------------------- #
# 5. 报表导航高亮修复：点工厂报表不应高亮进度报表
# --------------------------------------------------------------------------- #
def test_report_nav_active_isolation(env):
    c, _ = env
    _login(c, "mgr")
    # 进度报表页：进度报表高亮、工厂报表不高亮
    h_progress = c.get("/reports").data.decode()
    assert _nav_active(h_progress, "/reports") is True
    assert _nav_active(h_progress, "/reports/factory") is False
    # 工厂报表页：工厂报表高亮、进度报表不高亮（修复点）
    h_factory = c.get("/reports/factory").data.decode()
    assert _nav_active(h_factory, "/reports/factory") is True
    assert _nav_active(h_factory, "/reports") is False
    assert "工厂维度报表" in h_factory


# --------------------------------------------------------------------------- #
# 6. 使用引导引导卡渲染
# --------------------------------------------------------------------------- #
def test_dashboard_guide_card(env):
    c, _ = env
    _login(c, "mb")
    html = c.get("/").data.decode()
    assert 'id="guide"' in html
    assert "使用引导" in html
    assert "里程碑完成率" in html
    for step in ("提报需求", "经理审核", "认领与拆解", "推进与完成"):
        assert step in html


# --------------------------------------------------------------------------- #
# 7. 工厂可见性：成员只能看本工厂需求
# --------------------------------------------------------------------------- #
def test_member_factory_isolation(env):
    c, app = env
    # mc(FB) 提交一条需求
    _login(c, "mc")
    c.post("/req/new", data={"title": "FB的需求", "description": "d",
                             "priority": "中", "category": "通用"})
    _logout(c)
    # mb(FA) 看不到
    _login(c, "mb")
    h = c.get("/boards").data.decode()
    assert "FB的需求" not in h
    # mgr(FA, 审核所有项目) 能看到
    _logout(c)
    _login(c, "mgr")
    h = c.get("/boards").data.decode()
    assert "FB的需求" in h
    # mc 本人能看到
    _logout(c)
    _login(c, "mc")
    h = c.get("/boards").data.decode()
    assert "FB的需求" in h


def test_dashboard_project_metrics_follow_project_visibility(env):
    c, app = env
    with app.app_context():
        fa = Factory.query.filter_by(code="FA").first()
        fb = Factory.query.filter_by(code="FB").first()
        mb = User.query.filter_by(username="mb").first()
        mc = User.query.filter_by(username="mc").first()
        visible_project = Project(name="成员可见项目", status="active", active=1, factory_id=fa.id,
                                  created_at="2026-01-01 00:00:00")
        hidden_project = Project(name="成员不可见项目", status="active", active=1, factory_id=fb.id,
                                 created_at="2026-01-01 00:00:00")
        db.session.add_all([visible_project, hidden_project])
        db.session.commit()
        visible_project.members.append(mb)
        rv = Requirement(title="可见项目需求", description="d", project_id=visible_project.id, submitter_id=mb.id,
                         factory_id=fa.id, status="in_progress", created_at="2026-01-01 00:00:00")
        rh = Requirement(title="不可见项目需求", description="d", project_id=hidden_project.id, submitter_id=mc.id,
                         factory_id=fb.id, status="in_progress", created_at="2026-01-01 00:00:00")
        db.session.add_all([rv, rh])
        db.session.commit()
        db.session.add(ProjectMilestone(project_id=visible_project.id, name="可见里程碑", status="done",
                                        created_at="2026-01-01 00:00:00"))
        db.session.add(ProjectMilestone(project_id=hidden_project.id, name="隐藏里程碑", status="done",
                                        created_at="2026-01-01 00:00:00"))
        db.session.add(Subtask(req_id=rv.id, title="可见阻塞", assignee_id=mb.id, status="blocked", progress=10,
                               blocked_reason="等待", created_at="2026-01-01 00:00:00"))
        db.session.add(Subtask(req_id=rh.id, title="隐藏阻塞", assignee_id=mc.id, status="blocked", progress=10,
                               blocked_reason="等待", created_at="2026-01-01 00:00:00"))
        db.session.commit()

    _login(c, "mb")
    html = c.get("/").data.decode()
    assert "项目总数" in html
    with app.app_context():
        from app.services import dashboard_service
        user = User.query.filter_by(username="mb").first()
        data = dashboard_service.dashboard_data(user)
        assert data["project_total"] == 1
        assert data["milestone_total"] == 1
        assert data["milestone_done"] == 1
        assert data["blocked_tasks"] == 1
