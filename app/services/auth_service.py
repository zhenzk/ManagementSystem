# -*- coding: utf-8 -*-
"""认证相关业务：登录校验、登录/登出日志。"""
from app.extensions import db
from app.models import User, LoginLog
from app.utils import client_ip, audit


def authenticate(username, password):
    """返回已通过密码校验且未被禁用的 User，否则 None。"""
    user = User.query.filter_by(username=(username or "").strip()).first()
    if user and user.active and user.verify_password(password):
        return user
    return None


def record_login(user, user_agent=""):
    """写入登录日志，返回 login_log 主键（供登出时回填 logout_time）。"""
    log = LoginLog(
        user_id=user.id, ip=client_ip(),
        user_agent=(user_agent or "")[:200], login_time=_now(),
    )
    db.session.add(log)
    db.session.flush()
    audit(user, "登录", f"IP={client_ip()}")
    db.session.commit()
    return log.id


def record_logout(user, login_log_id):
    if login_log_id:
        log = db.session.get(LoginLog, login_log_id)
        if log:
            log.logout_time = _now()
    audit(user, "退出登录")
    db.session.commit()


def _now():
    from app.utils import now_str
    return now_str()


def _lock_until_str(mins):
    from datetime import datetime, timedelta
    return (datetime.now() + timedelta(minutes=mins)).strftime("%Y-%m-%d %H:%M:%S")


MAX_ATTEMPTS = 5
LOCK_MINS = 15


def login_attempt(username, password):
    """返回登录尝试详细结果，供视图决定提示与失败计数/锁定。"""
    from app.utils import now_str
    user = User.query.filter_by(username=(username or "").strip()).first()
    now = now_str()
    if not user:
        return {"ok": False, "reason": "no_user"}
    if not user.active:
        return {"ok": False, "reason": "disabled"}
    if user.locked_until and user.locked_until > now:
        return {"ok": False, "reason": "locked", "until": user.locked_until}
    if user.verify_password(password):
        user.failed_attempts = 0
        user.locked_until = None
        db.session.commit()
        return {"ok": True, "user": user}
    # 失败：累加并视情况锁定
    user.failed_attempts = (user.failed_attempts or 0) + 1
    if user.failed_attempts >= MAX_ATTEMPTS:
        user.locked_until = _lock_until_str(LOCK_MINS)
        db.session.commit()
        return {"ok": False, "reason": "locked", "until": user.locked_until, "locked_now": True}
    db.session.commit()
    return {"ok": False, "reason": "bad_password", "left": MAX_ATTEMPTS - user.failed_attempts}


def set_security(user, question, answer):
    """设置密保问题/答案（答案小写后 SHA-256 哈希存储，不存明文）。"""
    from app.utils import hash_security_answer
    user.security_question = (question or "").strip()
    user.security_answer = hash_security_answer(answer)
    db.session.commit()
    return True


def reset_by_question(user):
    """密保验证通过后重置为初始密码并强制改密。"""
    user.set_password("123456")
    user.force_reset = 1
    user.failed_attempts = 0
    user.locked_until = None
    db.session.commit()
    return True
