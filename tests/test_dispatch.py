# -*- coding: utf-8 -*-
"""经理调度三件套（指派 / 主认领转移 / 排期）+ 业务编号 的单测。

SECRET_KEY 未显式配置，create_app 回退到 config.py 默认值（测试进程内一致即可）。
"""
import pytest

from app import create_app
from app.extensions import db
from app.models import User, Claim
from app.services import requirement_service as rs


@pytest.fixture
def app():
    app = create_app({
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
    })
    with app.app_context():
        if not User.query.filter_by(username="member").first():
            for name, disp in (("member", "成员"), ("member2", "成员二")):
                u = User(username=name, display_name=disp, role="member",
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
            User.query.filter_by(username="member2").first(),
            User.query.filter_by(username="manager").first())


def test_req_no_generated(ctx):
    member, _, _ = _users()
    r = rs.create_requirement(member, {"title": "编号需求"})
    assert r.req_no, "业务编号必须生成"
    assert r.req_no.startswith("REQ-")
    assert r.req_no.endswith(f"-{r.id:04d}")


def test_assign_flow(ctx):
    member, member2, manager = _users()
    r = rs.create_requirement(member, {"title": "指派需求"})
    rs.review(r, manager, "approve")

    # 成员不可指派
    with pytest.raises(rs.RequirementError):
        rs.assign(r, member, member2.id)

    rs.assign(r, manager, member2.id, note="辛苦接一下")
    assert r.status == "in_progress"
    assert r.assignee_id == member2.id
    assert r.assigned_by == manager.id
    # 无主认领人时自动登记被指派人为主认领
    leader = Claim.query.filter_by(req_id=r.id, is_leader=1).first()
    assert leader and leader.user_id == member2.id


def test_assign_keeps_existing_leader(ctx):
    member, member2, manager = _users()
    r = rs.create_requirement(member, {"title": "指派不覆盖认领"})
    rs.review(r, manager, "approve")
    rs.claim(r, member)  # member 先自认领成为主认领
    rs.assign(r, manager, member2.id)
    leader = Claim.query.filter_by(req_id=r.id, is_leader=1).first()
    assert leader.user_id == member.id, "已有主认领时指派不应改认领关系"
    assert r.assignee_id == member2.id


def test_transfer_leader(ctx):
    member, member2, manager = _users()
    r = rs.create_requirement(member, {"title": "转移需求"})
    rs.review(r, manager, "approve")
    rs.claim(r, member)
    old = Claim.query.filter_by(req_id=r.id, is_leader=1).first()

    # 成员不可转移
    with pytest.raises(rs.RequirementError):
        rs.transfer_leader(r, member, member2.id)

    rs.transfer_leader(r, manager, member2.id, note="原认领人调岗")
    old_row = db.session.get(Claim, old.id)
    assert old_row.is_leader == 0 and old_row.status == "confirmed", "原主认领应降级为协同并保留"
    new_leader = Claim.query.filter_by(req_id=r.id, is_leader=1).first()
    assert new_leader.user_id == member2.id
    assert r.assignee_id == member2.id


def test_update_schedule(ctx):
    member, _, manager = _users()
    r = rs.create_requirement(member, {"title": "排期需求"})
    rs.review(r, manager, "approve")

    with pytest.raises(rs.RequirementError):
        rs.update_schedule(r, member, "2026-09-01", "2026-09-10")

    rs.update_schedule(r, manager, "2026-09-01", "2026-09-10")
    assert r.planned_start == "2026-09-01"
    assert r.planned_end == "2026-09-10"

    # 起止倒挂必须拒绝
    with pytest.raises(rs.RequirementError):
        rs.update_schedule(r, manager, "2026-09-20", "2026-09-10")
