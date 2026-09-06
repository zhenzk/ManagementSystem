# -*- coding: utf-8 -*-
"""轻量 CSRF 防护（同步器令牌模式），零第三方依赖。

工作方式：
1. 每个会话首次渲染页面时生成随机 token 存入 session；
2. 模板通过 <meta name="csrf-token"> 输出令牌，static/js/csrf.js 自动给
   所有 method=post 的表单注入 csrf_token 隐藏字段（无需逐个改表单）；
3. before_request 对所有写操作（POST/PUT/PATCH/DELETE）校验令牌，
   表单字段 csrf_token 或请求头 X-CSRF-Token 二选一。

测试/特殊场景可通过 config 关闭：TESTING=True 或 WTF_CSRF_ENABLED=False。
"""
import hmac
import os
import secrets

from flask import abort, request, session

_SESSION_KEY = "_csrf_token"
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def get_token():
    """返回当前会话的 CSRF token，不存在则生成。"""
    token = session.get(_SESSION_KEY)
    if not token:
        token = secrets.token_hex(32)
        session[_SESSION_KEY] = token
    return token


def csrf_enabled(app):
    if app.config.get("TESTING"):
        return False
    # 兼容 Flask-WTF 风格的开关（测试里已使用该键）
    if app.config.get("WTF_CSRF_ENABLED") is False:
        return False
    if app.config.get("CSRF_ENABLED") is False:
        return False
    if os.environ.get("REQ_MANAGE_CSRF", "1").strip().lower() in {"0", "false", "no", "off"}:
        return False
    return True


def protect():
    """before_request 钩子：校验写操作的 CSRF token。"""
    from flask import current_app
    if not csrf_enabled(current_app):
        return None
    if request.method in SAFE_METHODS:
        return None
    expected = session.get(_SESSION_KEY)
    sent = request.form.get("csrf_token") or request.headers.get("X-CSRF-Token", "")
    if not expected or not sent or not hmac.compare_digest(str(expected), str(sent)):
        abort(400, description="CSRF token 校验失败，请刷新页面后重试")
    return None
