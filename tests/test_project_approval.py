# -*- coding: utf-8 -*-
"""按项目指派多名审批经理 + 经理审核范围（审核所有项目 / 仅审核指派项目）测试。

固化安全红线，防止回归：
- 仅审核指派项目的经理只能审核/查看被指派到的项目；审核所有项目的经理/管理员审+看全部；
- 一个项目可指派多名负责经理，提交时一并通知；
- 提报只通知项目负责经理 + 审核所有项目的经理 + 管理员，不广播给无关经理；
- 项目管理仅 admin + 审核所有项目的经理可访问；审核范围仅 admin 可设置。
"""
import pytest

from app import create_app
from app.extensions import db
from app.models import User, Factory, Requirement, Project, Notification
from app.services import requirement_service as rs
from app.services import user_service
from app.services import notification_service as ns
from app.services.visibility import can_view_requirement


@pytest.fixture
def env():
    app = create_app({
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
        "SECRET_KEY": "test-secret",
    })
    with app.app_context():
        fa = Factory(name="一汽", code="A", created_at="2026-01-01 00:00:00")
        fb = Factory(name="二厂", code="B", created_at="2026-01-01 00:00:00")
        db.session.add_all([fa, fb])
        db.session.commit()
        fa_id, fb_id = fa.id, fb.id

        def add_user(uname, role, fid, scope=None):
            u = User(username=uname, display_name=uname, role=role,
                     active=1, created_at="x", factory_id=fid,
                     factory=db.session.get(Factory, fid).name)
            if scope is not None:
                u.manager_scope = scope
            u.set_password("p")
            db.session.add(u)
            db.session.commit()
            return u

        add_user("ma", "member", fa_id)          # 一汽成员
        add_user("mb", "member", fb_id)          # 二厂成员
        sm = add_user("sm", "manager", fa_id, "all")      # 审核所有项目的经理（一汽）
        nma = add_user("nma", "manager", fa_id, "assigned")  # 仅审核指派项目的经理（一汽）
        add_user("nmb", "manager", fb_id, "assigned")       # 仅审核指派项目的经理（二厂）
        admin = User.query.filter_by(username="admin").first()
        admin.set_password("p")
        admin.force_reset = 0  # 模拟已初始化密码的管理员（否则会被强制改密重定向）
        db.session.commit()

        # 项目 P：归属一汽，指派 nma 为负责经理（多经理后面再加）
        p = Project(name="设备管理", factory_id=fa_id, active=1, created_at="x")
        p.managers.append(nma)
        db.session.add(p)
        db.session.commit()
        p_id = p.id
        nm_a_id = nma.id
        nmb_id = User.query.filter_by(username="nmb").first().id
        sm_id = sm.id
        admin_id = admin.id

    yield app, fa_id, fb_id, p_id, nm_a_id, nmb_id, sm_id, admin_id


def _login(c, u, p="p"):
    c.post("/login", data={"username": u, "password": p})


def _logout(c):
    c.get("/logout")


# --------------------------------------------------------------------------- #
# 审批权限：仅审核指派项目的经理只能审自己被指派的项目
# --------------------------------------------------------------------------- #
def test_assigned_manager_reviews_own_project(env):
    app, fa_id, fb_id, p_id, nm_a_id, nmb_id, sm_id, admin_id = env
    with app.app_context():
        ma = User.query.filter_by(username="ma").first()
        r = rs.create_requirement(ma, {"title": "设备需求", "priority": "中", "project_id": str(p_id)})
        nma = db.session.get(User, nm_a_id)
        rs.review(r, nma, "approve")  # 被指派到该项目的经理可审
        assert r.status == "approved"


def test_assigned_manager_cannot_review_other_project(env):
    app, fa_id, fb_id, p_id, nm_a_id, nmb_id, sm_id, admin_id = env
    with app.app_context():
        ma = User.query.filter_by(username="ma").first()
        r = rs.create_requirement(ma, {"title": "设备需求2", "priority": "中", "project_id": str(p_id)})
        nmb = db.session.get(User, nmb_id)  # 二厂 assigned 经理，非该项目负责经理
        with pytest.raises(rs.RequirementError) as e:
            rs.review(r, nmb, "approve")
        assert e.value.code == 403


def test_all_scope_manager_reviews_any_project(env):
    app, fa_id, fb_id, p_id, nm_a_id, nmb_id, sm_id, admin_id = env
    with app.app_context():
        ma = User.query.filter_by(username="ma").first()
        r = rs.create_requirement(ma, {"title": "设备需求3", "priority": "中", "project_id": str(p_id)})
        sm = db.session.get(User, sm_id)
        rs.review(r, sm, "approve")  # 审核所有项目的经理可审任意项目
        assert r.status == "approved"


def test_assigned_manager_cannot_review_unassigned_project(env):
    app, fa_id, fb_id, p_id, nm_a_id, nmb_id, sm_id, admin_id = env
    with app.app_context():
        ma = User.query.filter_by(username="ma").first()
        r = rs.create_requirement(ma, {"title": "无项目需求", "priority": "中"})  # 未指定项目
        nma = db.session.get(User, nm_a_id)
        with pytest.raises(rs.RequirementError) as e:
            rs.review(r, nma, "approve")
        assert e.value.code == 403


def test_multiple_managers_on_project_all_can_review(env):
    app, fa_id, fb_id, p_id, nm_a_id, nmb_id, sm_id, admin_id = env
    with app.app_context():
        ma = User.query.filter_by(username="ma").first()
        p = db.session.get(Project, p_id)
        # 再指派一名 assigned 经理 nmb 到该项目（验证多经理）
        nmb = db.session.get(User, nmb_id)
        p.managers.append(nmb)
        db.session.commit()
        r = rs.create_requirement(ma, {"title": "多经理项目需求", "priority": "中", "project_id": str(p_id)})
        # 两名负责经理都能审核
        rs.review(r, db.session.get(User, nm_a_id), "approve")
        # 已通过，再验证 nmb 也能（用另一需求）
        r2 = rs.create_requirement(ma, {"title": "多经理项目需求2", "priority": "中", "project_id": str(p_id)})
        rs.review(r2, nmb, "approve")
        assert db.session.get(User, nm_a_id) in p.managers
        assert nmb in p.managers


# --------------------------------------------------------------------------- #
# 可见性：仅审核指派项目的经理看「本工厂 ∪ 被指派项目」（跨工厂项目可见）
# --------------------------------------------------------------------------- #
def test_assigned_manager_scope_view(env):
    app, fa_id, fb_id, p_id, nm_a_id, nmb_id, sm_id, admin_id = env
    with app.app_context():
        ma = User.query.filter_by(username="ma").first()
        mb = User.query.filter_by(username="mb").first()
        r_fa = rs.create_requirement(ma, {"title": "一汽本厂需求", "priority": "中"})       # 一汽，无项目
        r_fb = rs.create_requirement(mb, {"title": "二厂需求", "priority": "中"})           # 二厂，无项目
        r_proj = rs.create_requirement(mb, {"title": "二厂但属P项目", "priority": "中",
                                            "project_id": str(p_id)})                     # 二厂，但属 nma 负责的项目
        nma = db.session.get(User, nm_a_id)
        # 一汽本厂需求：可见（本工厂）
        assert can_view_requirement(nma, r_fa) is True
        # 二厂无项目需求：不可见（跨工厂且非自己项目）
        assert can_view_requirement(nma, r_fb) is False
        # 二厂但属于自己负责的项目：可见（跨工厂项目也算）
        assert can_view_requirement(nma, r_proj) is True


def test_assigned_manager_boards_isolated(env):
    app, fa_id, fb_id, p_id, nm_a_id, nmb_id, sm_id, admin_id = env
    with app.app_context():
        mb = User.query.filter_by(username="mb").first()
        rs.create_requirement(mb, {"title": "隔离-二厂无项目", "priority": "中"})
    c = app.test_client()
    _login(c, "nma")
    html = c.get("/boards").data.decode()
    assert "隔离-二厂无项目" not in html          # 看不到二厂非项目需求
    _logout(c)


# --------------------------------------------------------------------------- #
# 通知：提交只通知项目负责经理 + 审核所有项目的经理 + 管理员
# --------------------------------------------------------------------------- #
def test_notify_project_approvers_scoped(env):
    app, fa_id, fb_id, p_id, nm_a_id, nmb_id, sm_id, admin_id = env
    with app.app_context():
        ma = User.query.filter_by(username="ma").first()
        rs.create_requirement(ma, {"title": "通知测试需求", "priority": "中", "project_id": str(p_id)})
        recipients = {n.user_id for n in Notification.query.filter_by(action="提交需求").all()}
        # 包含：项目负责经理 nma、审核所有项目的经理 sm、管理员 admin
        assert nm_a_id in recipients
        assert sm_id in recipients
        assert admin_id in recipients
        # 不包含：其他 assigned 经理 nmb（不在该项目）
        assert nmb_id not in recipients


# --------------------------------------------------------------------------- #
# 审核范围设置（仅 admin）
# --------------------------------------------------------------------------- #
def test_finish_notifies_only_scoped_managers(env):
    """finish 的“需求测试”通知只发给：项目负责经理 + 审核所有项目的经理 + 管理员；
    不应广播给无关的“仅审核指派项目”经理（看不到该需求）。用 sm（审核所有项目的经理）执行 finish，
    以验证项目负责经理 nma（非执行者）会收到、而无关的仅审核指派经理 nmb 不会收到。"""
    app, fa_id, fb_id, p_id, nm_a_id, nmb_id, sm_id, admin_id = env
    with app.app_context():
        ma = User.query.filter_by(username="ma").first()
        r = rs.create_requirement(ma, {"title": "完成通知测试", "priority": "中", "project_id": str(p_id)})
        nma = db.session.get(User, nm_a_id)
        rs.review(r, nma, "approve")
        rs.claim(r, nma)                   # 主认领进入 in_progress
        rs.finish(r, db.session.get(User, sm_id))   # 由审核所有项目的经理提交测试
        recipients = {n.user_id for n in Notification.query.filter_by(action="需求测试").all()}
        assert nm_a_id in recipients        # 项目负责经理（仅审核指派）应收到
        assert admin_id in recipients       # 管理员应收到
        assert nmb_id not in recipients     # 无关的仅审核指派经理（二厂、非本项目）不应收到
        assert sm_id not in recipients      # sm 是执行者，按规则排除自身通知（符合预期）


def test_set_manager_scope(env):
    app, fa_id, fb_id, p_id, nm_a_id, nmb_id, sm_id, admin_id = env
    with app.app_context():
        admin = db.session.get(User, admin_id)
        user_service.set_manager_scope(nm_a_id, "all", admin.id)
        assert db.session.get(User, nm_a_id).manager_scope == "all"
        # 不能修改自己
        with pytest.raises(ValueError):
            user_service.set_manager_scope(admin_id, "assigned", admin.id)
        # 非经理不可设置
        ma = User.query.filter_by(username="ma").first()
        with pytest.raises(ValueError):
            user_service.set_manager_scope(ma.id, "all", admin.id)


# --------------------------------------------------------------------------- #
# 项目目录权限：所有经理 + admin 可见目录；管理动作（启停 / 改负责经理）仅限
# admin、审核所有项目的经理、以及该项目的负责经理
# --------------------------------------------------------------------------- #
def test_projects_page_access_control(env):
    app, fa_id, fb_id, p_id, nm_a_id, nmb_id, sm_id, admin_id = env
    c = app.test_client()
    # 仅审核指派项目的经理现在也能查看项目目录（自 v6 起对所有经理开放）
    _login(c, "nmb")
    assert c.get("/projects").status_code == 200
    _logout(c)
    # 审核所有项目的经理可访问
    _login(c, "sm")
    assert c.get("/projects").status_code == 200
    _logout(c)
    # 管理员可创建含多名负责经理的项目
    _login(c, "admin")
    assert c.get("/projects").status_code == 200
    resp = c.post("/projects", data={
        "name": "新工艺项目",
        "manager_ids": [str(sm_id), str(nm_a_id)],
    })
    assert resp.status_code == 302
    with app.app_context():
        from app.models.project import project_managers
        np = Project.query.filter_by(name="新工艺项目").first()
        assert np is not None
        ids = {r.manager_id for r in db.session.query(project_managers).filter_by(project_id=np.id).all()}
        assert sm_id in ids and nm_a_id in ids
    _logout(c)
    # nmb 不是该项目负责经理 → 无管理权限（启停被拒）
    _login(c, "nmb")
    with app.app_context():
        npid = Project.query.filter_by(name="新工艺项目").first().id
    assert c.post(f"/projects/{npid}/toggle").status_code == 403
    _logout(c)
