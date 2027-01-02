# -*- coding: utf-8 -*-
"""注册/改工厂 factory_id 守卫：非数字给明确提示，不闪英文 int 报错。"""
import pytest

from app import create_app
from app.extensions import db
from app.models import Factory, User
from app.services import user_service


def _app():
    app = create_app({
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
        "SECRET_KEY": "t",
    })
    return app


def test_register_malformed_factory_id_clear_message():
    app = _app()
    with app.app_context():
        with pytest.raises(ValueError, match="工厂不存在"):
            user_service.register("E1001", "张三", "abc", "pw")
        assert User.query.filter_by(employee_id="E1001").first() is None


def test_set_factory_malformed_id_clear_message_and_keeps_factory():
    app = _app()
    with app.app_context():
        fa = Factory.query.first()
        assert fa is not None
        user = User.query.filter_by(username="admin").first()
        user.factory_id, user.factory = fa.id, fa.name
        db.session.commit()
        uid, fa_id = user.id, fa.id
        with pytest.raises(ValueError, match="工厂不存在"):
            user_service.set_factory(uid, "1x")
        db.session.expire_all()
        assert db.session.get(User, uid).factory_id == fa_id


def test_register_valid_factory_id_still_works():
    app = _app()
    with app.app_context():
        fa = Factory.query.first()
        user = user_service.register("E1002", "李四", str(fa.id), "pw")
        assert user.factory_id == fa.id
