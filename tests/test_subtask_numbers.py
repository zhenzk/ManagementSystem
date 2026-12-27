# -*- coding: utf-8 -*-
"""子任务数字字段守卫：非数字给明确 400、负工时夹紧，不落笼统 500。"""
import pytest

from app import create_app
from app.extensions import db
from app.models import User
from app.services import requirement_service as rs


@pytest.fixture
def ctx():
    app = create_app({
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
        "SECRET_KEY": "t",
    })
    with app.app_context():
        if not User.query.filter_by(username="member").first():
            u = User(username="member", display_name="成员", role="member",
                     active=1, created_at="2026-01-01 00:00:00")
            u.set_password("pwd")
            db.session.add(u)
            db.session.commit()
        yield


def _claimed():
    member = User.query.filter_by(username="member").first()
    manager = User.query.filter_by(username="manager").first()
    r = rs.create_requirement(member, {"title": "数字守卫需求", "priority": "高"})
    rs.review(r, manager, "approve")
    rs.claim(r, member)
    return member, r


def test_add_subtask_rejects_non_numeric_hours(ctx):
    member, r = _claimed()
    with pytest.raises(rs.RequirementError) as exc:
        rs.add_subtask(r, member, "子任务", assignee_id=member.id,
                       estimate_hours="abc")
    assert exc.value.code == 400
    assert len(r.subtasks) == 0


def test_add_subtask_clamps_negative_hours(ctx):
    member, r = _claimed()
    rs.add_subtask(r, member, "子任务", assignee_id=member.id,
                   estimate_hours="-5")
    assert r.subtasks[0].estimate_hours == 0


def test_update_subtask_rejects_non_numeric_progress_and_hours(ctx):
    member, r = _claimed()
    rs.add_subtask(r, member, "子任务", assignee_id=member.id)
    sub = r.subtasks[0]
    with pytest.raises(rs.RequirementError) as exc:
        rs.update_subtask(sub, member, "doing", "half")
    assert exc.value.code == 400
    with pytest.raises(rs.RequirementError) as exc:
        rs.update_subtask(sub, member, "doing", 50, actual_hours="1h")
    assert exc.value.code == 400
