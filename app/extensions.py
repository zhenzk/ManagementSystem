# -*- coding: utf-8 -*-
"""全局扩展（数据库连接、登录管理）。在 create_app 中初始化。"""
import sqlite3

from sqlalchemy import event
from sqlalchemy.engine import Engine
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager

db = SQLAlchemy()
login_manager = LoginManager()
login_manager.login_view = "auth.login"
login_manager.login_message = "请先登录后再操作"


@event.listens_for(Engine, "connect")
def _sqlite_pragmas(dbapi_conn, conn_record):
    """企业级并发加固：多用户同时写时避免 'database is locked'。

    - busy_timeout：锁等待超时（毫秒），让写冲突自动退避重试而非立即报错。
    - WAL：写不阻塞读、并发写入更安全（仅对文件库生效；内存库跳过）。
    """
    if not isinstance(dbapi_conn, sqlite3.Connection):
        return
    try:
        dbapi_conn.execute("PRAGMA busy_timeout=30000")
        rows = dbapi_conn.execute("PRAGMA database_list").fetchall()
        main_path = rows[0][2] if rows else ""
        if main_path and main_path != ":memory:":
            dbapi_conn.execute("PRAGMA journal_mode=WAL")
            dbapi_conn.execute("PRAGMA synchronous=NORMAL")
    except Exception:
        # 任何异常都不应阻断连接建立
        pass
