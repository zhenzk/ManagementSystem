# -*- coding: utf-8 -*-
"""看板 ID 筛选参数守卫：project_id/factory_id/assignee_id 非数字忽略该筛选，不 500。"""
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


def test_malformed_board_id_filters_fall_back_instead_of_500():
    client = _client()
    assert client.get("/boards?project_id=abc").status_code == 200
    assert client.get("/boards?factory_id=1.5").status_code == 200
    assert client.get("/boards?assignee_id=me").status_code == 200
    assert client.get(
        "/boards?project_id=x&factory_id=y&assignee_id=z").status_code == 200


def test_valid_board_id_filters_still_apply():
    client = _client()
    # 不存在的数字 ID 应正常返回空看板（200），而不是报错
    assert client.get("/boards?project_id=999999").status_code == 200
    assert client.get("/boards?assignee_id=999999").status_code == 200
