# -*- coding: utf-8 -*-
"""闭环与触达补强测试：

- 自提自领（提交人=主认领人）不得自验收/打回，须经理把关；done 后提交人仍可关闭归档；
- 被驳回后重提、撤回后恢复，均须通知审批人（站内通知）；
- 顶栏搜索支持业务编号（含 # 前缀）；
- 密保答案哈希存储与校验（新哈希 + 旧明文兼容）。
"""
import pytest

from app import create_app
from app.extensions import db
from app.models import User, Notification, Claim
from app.services import requirement_service as rs
from app.utils import hash_security_answer, verify_security_answer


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


def _notify_actions(user_id):
    return [n.action for n in Notification.query.filter_by(user_id=user_id).all()]


def test_self_claimed_cannot_self_accept(ctx):
    member, manager = _users()
    r = rs.create_requirement(member, {"title": "自提自领需求"})
    rs.review(r, manager, "approve")
    rs.claim(r, member)  # 提交人自己认领
    rs.add_subtask(r, member, "子任务", assignee_id=member.id)
    rs.update_subtask(r.subtasks[0], member, "done", 100)
    rs.finish(r, member)

    with pytest.raises(rs.RequirementError):
        rs.accept(r, member, "自验收通过")
    with pytest.raises(rs.RequirementError):
        rs.reopen(r, member, "自己打回")
    assert r.status == "testing"

    rs.accept(r, manager, "经理验收")
    assert r.status == "done"
    # done 后提交人仍可关闭归档
    rs.close(r, member, "归档关闭")
    assert r.status == "closed"


def test_submit_accept_when_other_claimed(ctx):
    """非自提自领的常规流：提交人验收他人的交付不受影响。"""
    member, manager = _users()
    submitter = User(username="submitter3", display_name="提交人三", role="member",
                     active=1, created_at="2026-01-01 00:00:00")
    submitter.set_password("p")
    db.session.add(submitter)
    db.session.commit()
    r = rs.create_requirement(submitter, {"title": "常规验收需求"})
    rs.review(r, manager, "approve")
    rs.claim(r, member)
    rs.finish(r, member)
    rs.accept(r, submitter, "提交人验收")
    assert r.status == "done"


def test_resubmit_notifies_approvers(ctx):
    member, manager = _users()
    r = rs.create_requirement(member, {"title": "重提通知需求"})
    rs.review(r, manager, "reject", reason="需要补充背景")
    before = len([a for a in _notify_actions(manager.id) if a == "重新提报"])
    rs.resubmit(r, member, {"title": "重提通知需求（补充背景）", "description": "补充"})
    after = len([a for a in _notify_actions(manager.id) if a == "重新提报"])
    assert after == before + 1, "重提后必须通知审批经理"
    assert r.status == "pending"


def test_unwithdraw_notifies_approvers(ctx):
    member, manager = _users()
    r = rs.create_requirement(member, {"title": "撤回恢复需求"})
    rs.withdraw(r, member)
    before = len([a for a in _notify_actions(manager.id) if a == "重新提交"])
    rs.unwithdraw(r, member)
    after = len([a for a in _notify_actions(manager.id) if a == "重新提交"])
    assert after == before + 1, "撤回恢复后必须通知审批经理"


def test_search_matches_req_no(ctx):
    from app.services import requirement_repo as rq
    member, _ = _users()
    r = rs.create_requirement(member, {"title": "编号搜索需求"})
    for kw in (r.req_no, r.req_no.lstrip("REQ"), "#" + r.req_no.split("-")[-1], r.req_no.lower()):
        hits = rq.filtered(member, {"q": kw}).all()
        assert r.id in [x.id for x in hits], f"搜索 {kw!r} 应命中 {r.req_no}"


def test_security_answer_hash_and_legacy(ctx):
    # 新答案：哈希存储
    assert hash_security_answer("旺财") == hash_security_answer(" 旺财 ".strip())
    assert hash_security_answer("旺财") != "旺财"
    stored = hash_security_answer("旺财")
    assert verify_security_answer(stored, "旺财")
    assert not verify_security_answer(stored, "别的答案")
    # 旧明文兼容
    assert verify_security_answer("旺财", "旺财")
    assert not verify_security_answer("旺财", "错答案")
    assert not verify_security_answer(None, "任意")
