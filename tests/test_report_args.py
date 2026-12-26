# -*- coding: utf-8 -*-
"""报表页查询参数守卫：weeks/person/day 非法值回退默认，不 500。"""
from app import create_app
from app.models import User


def _client():
    app = create_app({
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
        "SECRET_KEY": "t",
    })
    client = app.test_client()
    with app.app_context():
        admin_id = User.query.filter_by(username="admin").first().id
    with client.session_transaction() as sess:
        sess["_user_id"] = str(admin_id)
        sess["_fresh"] = True
    return client


def test_malformed_weeks_falls_back_instead_of_500():
    client = _client()
    assert client.get("/workload?weeks=abc").status_code == 200
    assert client.get("/schedule?weeks=1.5").status_code == 200
    assert client.get("/workload?weeks=999").status_code == 200


def test_malformed_person_and_day_fall_back_instead_of_500():
    client = _client()
    assert client.get("/reports?person=abc&day=not-a-date").status_code == 200
    assert client.get("/reports/export?person=abc&day=2026-13-40").status_code == 200
