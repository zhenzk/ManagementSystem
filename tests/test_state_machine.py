# -*- coding: utf-8 -*-
"""需求状态机 + 认证的单测。用内存 SQLite，每次重建。"""
import pytest

from app import create_app
from app.extensions import db
from app.models import User
from app.services import requirement_service as rs, auth_service


@pytest.fixture
def app():
    # create_app 会在空库时自动 seed admin / manager 账号
    app = create_app({
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
    })
    with app.app_context():
        # 额外补一个普通成员用于认领/协同测试
        if not User.query.filter_by(username="member").first():
            u = User(username="member", display_name="成员", role="member",
                     active=1, created_at="2026-01-01 00:00:00")
            u.set_password("pwd")
            db.session.add(u)
            db.session.commit()
    yield app


@pytest.fixture
def ctx(app):
    with app.app_context():
        yield


def _users():
    return (User.query.filter_by(username="member").first(),
            User.query.filter_by(username="manager").first())


def test_happy_path(ctx):
    member, manager = _users()
    r = rs.create_requirement(member, {"title": "端到端需求", "priority": "高"})
    assert r.status == "pending"

    rs.review(r, manager, "approve")
    assert r.status == "approved"

    rs.claim(r, member)
    assert r.status == "in_progress"
    leader = next(c for c in r.claims if c.is_leader)
    assert leader.user_id == member.id

    rs.add_subtask(r, member, "子任务1", assignee_id=member.id, role_tag="后端")
    assert len(r.subtasks) == 1

    rs.update_subtask(r.subtasks[0], member, "done", 100)
    assert r.subtasks[0].status == "done"

    rs.finish(r, member)
    assert r.status == "testing"

    # 自提自领（提交人=主认领人）不允许自验收，须经理把关
    with pytest.raises(rs.RequirementError):
        rs.accept(r, member, "自验收")

    rs.accept(r, manager, "验收通过")
    assert r.status == "done"
    assert r.acceptance_note == "验收通过"

    rs.close(r, member, "关闭说明", "复盘摘要")
    assert r.status == "closed"
    assert r.close_note == "关闭说明"
    assert r.retrospective == "复盘摘要"


def test_reject_requires_reason(ctx):
    member, manager = _users()
    r = rs.create_requirement(member, {"title": "需驳回"})
    with pytest.raises(rs.RequirementError):
        rs.review(r, manager, "reject", reason=None)
    rs.review(r, manager, "reject", reason="不符合规范")
    assert r.status == "rejected"


def test_plan_then_claim(ctx):
    member, manager = _users()
    r = rs.create_requirement(member, {"title": "排期需求"})
    rs.review(r, manager, "approve")
    rs.plan(r, manager)
    assert r.status == "planned"
    rs.claim(r, member)
    assert r.status == "in_progress"


def test_blocked_subtask_requires_reason(ctx):
    member, manager = _users()
    r = rs.create_requirement(member, {"title": "阻塞需求"})
    rs.review(r, manager, "approve")
    rs.claim(r, member)
    rs.add_subtask(r, member, "子任务B", assignee_id=member.id)
    with pytest.raises(rs.RequirementError):
        rs.update_subtask(r.subtasks[0], member, "blocked", 20, blocked_reason="")
    rs.update_subtask(r.subtasks[0], member, "blocked", 20, blocked_reason="等待外部接口")
    assert r.subtasks[0].status == "blocked"


def test_reopen_from_testing_requires_reason(ctx):
    member, manager = _users()
    r = rs.create_requirement(member, {"title": "打回需求"})
    rs.review(r, manager, "approve")
    rs.claim(r, member)
    rs.add_subtask(r, member, "子任务", assignee_id=member.id)
    rs.update_subtask(r.subtasks[0], member, "done", 100)
    rs.finish(r, member)
    assert r.status == "testing"
    with pytest.raises(rs.RequirementError):
        rs.reopen(r, manager, "")
    rs.reopen(r, manager, "验收不通过")
    assert r.status == "in_progress"
    assert r.acceptance_note == "验收不通过"


def test_non_manager_cannot_review(ctx):
    member, _ = _users()
    other = User(username="m2", display_name="m2", role="member",
                 active=1, created_at="x")
    other.set_password("p")
    db.session.add(other)
    db.session.commit()
    r = rs.create_requirement(member, {"title": "越权审核"})
    with pytest.raises(rs.RequirementError):
        rs.review(r, other, "approve")


def test_finish_blocked_by_open_subtask(ctx):
    member, manager = _users()
    r = rs.create_requirement(member, {"title": "完成校验"})
    rs.review(r, manager, "approve")
    rs.claim(r, member)
    rs.add_subtask(r, member, "子任务A", assignee_id=member.id)
    with pytest.raises(rs.RequirementError):
        rs.finish(r, member)
    rs.update_subtask(r.subtasks[0], member, "done", 100)
    rs.finish(r, member)
    assert r.status == "testing"
    # 自提自领：testing 中的关闭等价于验收，须经理执行
    rs.close(r, manager)
    assert r.status == "closed"


def test_duplicate_claim_rejected(ctx):
    member, manager = _users()
    r = rs.create_requirement(member, {"title": "重复认领"})
    rs.review(r, manager, "approve")
    rs.claim(r, member)
    with pytest.raises(rs.RequirementError):
        rs.claim(r, member)


def test_resubmit_after_reject(ctx):
    member, manager = _users()
    r = rs.create_requirement(member, {"title": "重提"})
    rs.review(r, manager, "reject", reason="原因")
    assert r.status == "rejected"
    rs.resubmit(r, member, {"title": "重提改版", "priority": "中"})
    assert r.status == "pending"


def test_auth_ok_and_wrong_password(ctx):
    u = User(username="lu", display_name="登录", role="member", active=1, created_at="x")
    u.set_password("secret")
    db.session.add(u)
    db.session.commit()
    assert auth_service.authenticate("lu", "secret") is not None
    assert auth_service.authenticate("lu", "wrong") is None


def test_auth_disabled_user(ctx):
    u = User(username="dis", display_name="禁用", role="member", active=1, created_at="x")
    u.set_password("secret")
    db.session.add(u)
    db.session.commit()
    assert auth_service.authenticate("dis", "secret") is not None
    u.active = 0
    db.session.commit()
    assert auth_service.authenticate("dis", "secret") is None


def test_decide_claim_cannot_modify_leader(ctx):
    """主认领记录不得被协同确认流程修改（防止主认领被置为 rejected 后需求卡死）。"""
    member, manager = _users()
    r = rs.create_requirement(member, {"title": "主认领守卫", "priority": "中"})
    rs.review(r, manager, "approve")
    rs.claim(r, member)  # member 成为主认领人
    leader_claim = next(c for c in r.claims if c.is_leader)
    other = User(username="m3", display_name="m3", role="member", active=1, created_at="x")
    other.set_password("p")
    db.session.add(other)
    db.session.commit()
    # 另一名普通成员无权处置主认领记录
    with pytest.raises(rs.RequirementError):
        rs.decide_claim(leader_claim, other, "reject")
    # 经理也不能通过协同流程修改主认领记录，避免主认领被拒后需求卡死
    with pytest.raises(rs.RequirementError):
        rs.decide_claim(leader_claim, manager, "confirm")
    assert leader_claim.status == "confirmed"


def test_acceptance_must_be_submitter_or_manager(ctx):
    """交付人与验收人分离：主认领人不可自验收非本人提交的需求。"""
    member, manager = _users()
    submitter = User(username="submitter", display_name="提交人", role="member", active=1, created_at="x")
    submitter.set_password("p")
    db.session.add(submitter)
    db.session.commit()

    r = rs.create_requirement(submitter, {"title": "验收权限需求", "priority": "中"})
    rs.review(r, manager, "approve")
    rs.claim(r, member)
    rs.finish(r, member)
    assert r.status == "testing"

    with pytest.raises(rs.RequirementError):
        rs.accept(r, member, "自验收")
    assert r.status == "testing"

    rs.accept(r, submitter, "提交人验收通过")
    assert r.status == "done"
    assert r.accepted_by == submitter.id


def test_reopen_must_be_submitter_or_manager(ctx):
    """测试打回同样不能由主认领执行者自处理，应由提交人或经理确认。"""
    member, manager = _users()
    submitter = User(username="submitter2", display_name="提交人2", role="member", active=1, created_at="x")
    submitter.set_password("p")
    db.session.add(submitter)
    db.session.commit()

    r = rs.create_requirement(submitter, {"title": "验收打回权限", "priority": "中"})
    rs.review(r, manager, "approve")
    rs.claim(r, member)
    rs.finish(r, member)
    with pytest.raises(rs.RequirementError):
        rs.reopen(r, member, "自己打回")
    rs.reopen(r, submitter, "提交人验收不通过")
    assert r.status == "in_progress"