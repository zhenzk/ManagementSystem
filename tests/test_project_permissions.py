# -*- coding: utf-8 -*-
"""项目级权限 + P1/P2 优化的功能测试（隔离内存库）。
覆盖：
- 成员以「归属项目」跨厂查看需求
- 经理目录对所有经理开放；仅指派经理对非自己项目无管理权限、可创建并自动归属
- 项目详情：非负责经理仅见维护概览（不含需求明细）
- 催办 24h 频控去重
- Excel 导出路由
- 需求归档：默认不出现在看板，可恢复
"""
import pytest

from app import create_app
from app.extensions import db
from app.models import Factory, User, Requirement, Project, ProjectMilestone, ProjectMemberRole
from app.services import reminder_service as rms


@pytest.fixture
def penv():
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
        ma = User(username="ma", display_name="成员A", role="member",
                  factory_id=fa_id, factory="FA", active=1, created_at="2026-01-01 00:00:00")
        mb = User(username="mb", display_name="成员B", role="member",
                  factory_id=fb_id, factory="FB", active=1, created_at="2026-01-01 00:00:00")
        mc = User(username="mc", display_name="成员C", role="member",
                  factory_id=fa_id, factory="FA", active=1, created_at="2026-01-01 00:00:00")
        mall = User(username="mall", display_name="经理全部", role="manager",
                    factory_id=fa_id, factory="FA", active=1, created_at="2026-01-01 00:00:00")
        massigned = User(username="massigned", display_name="经理指派", role="manager",
                         factory_id=fb_id, factory="FB", active=1, manager_scope="assigned",
                         created_at="2026-01-01 00:00:00")
        adm = User(username="adm", display_name="管理员", role="admin",
                   factory_id=fa_id, factory="FA", active=1, created_at="2026-01-01 00:00:00")
        for u in (ma, mb, mc, mall, massigned, adm):
            u.set_password("p")
        db.session.add_all([ma, mb, mc, mall, massigned, adm])
        db.session.commit()
        # 项目：projA(FA, mall 负责) / projB(FB, massigned 负责)
        projA = Project(name="项目A", description="", factory_id=fa_id, active=1,
                        created_at="2026-01-01 00:00:00")
        projB = Project(name="项目B", description="", factory_id=fb_id, active=1,
                        created_at="2026-01-01 00:00:00")
        db.session.add_all([projA, projB])
        db.session.commit()
        projA.managers.append(mall)
        projB.managers.append(massigned)
        # 成员 ma(FB? no, FA) 归属跨厂项目 projB(FB) —— 验证跨厂可见
        projB.members.append(ma)
        db.session.commit()
        ids = dict(fa_id=fa_id, fb_id=fb_id, ma_id=ma.id, mb_id=mb.id, mc_id=mc.id,
                   mall_id=mall.id, massigned_id=massigned.id, adm_id=adm.id,
                   projA_id=projA.id, projB_id=projB.id)
    with app.test_client() as c:
        yield c, app, ids


def _login(c, u, p="p"):
    c.post("/login", data={"username": u, "password": p})


def _logout(c):
    c.get("/logout")


# --------------------------------------------------------------------------- #
# 1. 成员以「归属项目」跨厂查看需求
# --------------------------------------------------------------------------- #
def test_member_sees_project_requirements_cross_factory(penv):
    c, app, ids = penv
    # mb(FB) 提交一条归属 projB 的需求（req 工厂为 FB）
    with app.app_context():
        r = Requirement(title="跨厂需求", description="d", priority="中", category="通用",
                        project_id=ids["projB_id"], submitter_id=ids["mb_id"],
                        factory_id=ids["fb_id"], status="in_progress",
                        deadline="2099-01-01", created_at="2026-01-01 00:00:00")
        db.session.add(r)
        db.session.commit()
        rid = r.id
    # ma(FA) 是 projB 成员 → 跨厂可见
    _login(c, "ma")
    h = c.get("/boards").data.decode()
    assert "跨厂需求" in h
    # mc(FA) 非 projB 成员 → 不可见
    _logout(c)
    _login(c, "mc")
    h = c.get("/boards").data.decode()
    assert "跨厂需求" not in h
    # 非成员访问 projB 详情 → 403
    assert c.get(f"/projects/{ids['projB_id']}").status_code == 403
    # 成员(ma)访问自己归属项目详情 → 200 且可见需求明细
    _logout(c)
    _login(c, "ma")
    h = c.get(f"/projects/{ids['projB_id']}").data.decode()
    assert "跨厂需求" in h


# --------------------------------------------------------------------------- #
# 2. 仅指派经理：目录可见 + 非自己项目无管理权 + 可创建并自动归属
# --------------------------------------------------------------------------- #
def test_assigned_manager_directory_and_create(penv):
    c, app, ids = penv
    _login(c, "massigned")
    assert c.get("/projects").status_code == 200
    assert c.post(f"/projects/{ids['projA_id']}/toggle").status_code == 403
    c.post("/projects", data={
        "name": "新项目C", "code": "PRJ-C", "goal": "验证项目实体升级",
        "status": "planning", "priority": "高", "start_date": "2026-01-10",
        "end_date": "2026-02-10"
    })
    with app.app_context():
        from app.models import Project, User
        p = Project.query.filter_by(name="新项目C").first()
        assert p is not None
        u = User.query.filter_by(username="massigned").first()
        assert u.id in {m.id for m in p.managers}
        assert p.code == "PRJ-C"
        assert p.goal == "验证项目实体升级"
        assert p.status == "planning"
        assert p.priority == "高"
        assert p.start_date == "2026-01-10"
        assert p.end_date == "2026-02-10"
        pid = p.id
    assert c.post(f"/projects/{pid}/toggle").status_code in (200, 302)


# --------------------------------------------------------------------------- #
# 3. 项目详情：非负责经理仅见维护概览，负责经理可见明细
# --------------------------------------------------------------------------- #
def test_project_detail_content_isolation(penv):
    c, app, ids = penv
    # projA 由 mall 负责；massigned(仅指派) 不是其经理
    with app.app_context():
        r = Requirement(title="项目A需求", description="d", priority="中", category="通用",
                        project_id=ids["projA_id"], submitter_id=ids["mb_id"],
                        factory_id=ids["fb_id"], status="in_progress",
                        deadline="2099-01-01", created_at="2026-01-01 00:00:00")
        db.session.add(r)
        db.session.commit()
    _login(c, "massigned")
    h = c.get(f"/projects/{ids['projA_id']}").data.decode()
    assert "维护概览" in h or "仅有维护概览权限" in h
    # 非负责经理看不到需求明细标题
    assert "项目A需求" not in h
    # mall 是 projA 负责经理 → 可见明细
    _logout(c)
    _login(c, "mall")
    h = c.get(f"/projects/{ids['projA_id']}").data.decode()
    assert "项目A需求" in h
    assert "验收通过率" in h
    assert "项目健康度" in h


def test_project_member_roles_and_milestones_display(penv):
    c, app, ids = penv
    with app.app_context():
        p = db.session.get(Project, ids["projA_id"])
        db.session.add(ProjectMemberRole(project_id=p.id, user_id=ids["mc_id"], role_name="测试负责人"))
        db.session.add(ProjectMilestone(project_id=p.id, name="完成测试", description="里程碑说明", target_date="2026-02-01", status="doing", owner_id=ids["mall_id"], created_at="2026-01-01 00:00:00"))
        db.session.commit()
    _login(c, "mall")
    h = c.get(f"/projects/{ids['projA_id']}").data.decode()
    assert "成员职责" in h
    assert "测试负责人" in h
    assert "里程碑" in h
    assert "完成测试" in h


# --------------------------------------------------------------------------- #
# 4. 催办 24h 频控去重
# --------------------------------------------------------------------------- #
def test_urge_cooldown_dedup(penv):
    c, app, ids = penv
    with app.app_context():
        from datetime import date
        r = Requirement(title="逾期需求", description="d", priority="中", category="通用",
                        project_id=ids["projA_id"], submitter_id=ids["mb_id"],
                        factory_id=ids["fb_id"], status="in_progress",
                        deadline="2020-01-01", created_at="2026-01-01 00:00:00")
        db.session.add(r)
        db.session.commit()
        rid = r.id
        actor = User.query.filter_by(username="mall").first()
        req = db.session.get(Requirement, rid)
        # 第一次催办成功
        assert rms.urge(req, actor) == "已发送催办提醒"
        # 冷却期内再次催办应被拒
        req2 = db.session.get(Requirement, rid)
        with pytest.raises(ValueError):
            rms.urge(req2, actor)


# --------------------------------------------------------------------------- #
# 5. Excel 导出路由
# --------------------------------------------------------------------------- #
def test_excel_export_route(penv):
    c, app, ids = penv
    _login(c, "mall")
    resp = c.get("/reports/export?fmt=xlsx")
    assert resp.status_code == 200
    assert "spreadsheetml" in resp.headers.get("Content-Type", "")


# --------------------------------------------------------------------------- #
# 6. 需求归档：默认不出现，可恢复
# --------------------------------------------------------------------------- #
def test_archive_hides_from_boards(penv):
    c, app, ids = penv
    with app.app_context():
        r = Requirement(title="待归档需求", description="d", priority="中", category="通用",
                        project_id=ids["projA_id"], submitter_id=ids["mb_id"],
                        factory_id=ids["fb_id"], status="done",
                        deadline="2099-01-01", created_at="2026-01-01 00:00:00")
        db.session.add(r)
        db.session.commit()
        rid = r.id
    _login(c, "mall")
    assert "待归档需求" in c.get("/boards").data.decode()
    # 归档
    assert c.post(f"/req/{rid}/archive").status_code in (200, 302)
    assert "待归档需求" not in c.get("/boards").data.decode()
    # 已归档视图可见
    assert "待归档需求" in c.get("/boards?archived=1").data.decode()
    # 恢复
    assert c.post(f"/req/{rid}/unarchive").status_code in (200, 302)
    assert "待归档需求" in c.get("/boards").data.decode()


def test_project_detail_rate_handles_no_active_requirements(penv):
    c, app, ids = penv
    with app.app_context():
        db.session.add(Requirement(title="仅待审需求", description="d", priority="中", category="通用",
                                   project_id=ids["projA_id"], submitter_id=ids["ma_id"],
                                   factory_id=ids["fa_id"], status="pending",
                                   deadline="2099-01-01", created_at="2026-01-01 00:00:00"))
        db.session.commit()
    _login(c, "mall")
    resp = c.get(f"/projects/{ids['projA_id']}")
    assert resp.status_code == 200
    html = resp.data.decode()
    assert "仅待审需求" in html
    assert "完成率" in html
