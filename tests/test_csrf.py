# -*- coding: utf-8 -*-
"""CSRF 防护与附件目录安全测试。

- 开启 CSRF（非 TESTING）时，不带 token 的 POST 一律 400；
- 登录页渲染出 token，带正确 token 可正常提交；
- 附件不再落在 static/uploads（防止免鉴权直出）。
"""
import re

from app import create_app
from app.services import attachment_service as atts


def _app():
    # SECRET_KEY 缺省回退 config.py 默认值，避免在测试里硬编码密钥
    return create_app({
        "TESTING": False,  # 关键：非测试模式才启用 CSRF 校验
        "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
        "PROPAGATE_EXCEPTIONS": False,
    })


def _meta_token(html):
    m = re.search(r'name="csrf-token" content="([0-9a-f]+)"', html)
    return m.group(1) if m else None


def test_post_without_token_rejected():
    app = _app()
    c = app.test_client()
    c.get("/login")  # 建立会话
    rv = c.post("/login", data={"username": "admin", "password": "admin123"})
    assert rv.status_code == 400


def test_post_with_token_accepted():
    app = _app()
    c = app.test_client()
    html = c.get("/login").get_data(as_text=True)
    token = _meta_token(html)
    assert token, "登录页应输出 csrf-token meta"
    rv = c.post("/login", data={
        "username": "admin", "password": "admin123", "csrf_token": token,
    }, follow_redirects=False)
    assert rv.status_code in (302, 200), f"带 token 的合法 POST 不应被拦截: {rv.status_code}"


def test_wrong_token_rejected():
    app = _app()
    c = app.test_client()
    c.get("/login")
    rv = c.post("/login", data={
        "username": "admin", "password": "admin123", "csrf_token": "0" * 64,
    })
    assert rv.status_code == 400


def test_testing_mode_csrf_off():
    """TESTING/WTF_CSRF_ENABLED=False 时不校验，保持既有测试兼容。"""
    app = create_app({
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
        "SECRET_KEY": "t",
    })
    c = app.test_client()
    rv = c.post("/login", data={"username": "admin", "password": "admin123"})
    assert rv.status_code != 400


def test_upload_dir_outside_static():
    assert "static" not in atts.UPLOAD_DIR.replace("/", "\\").split("\\"), \
        "附件目录不得位于 static 之下（防止免鉴权直出）"
