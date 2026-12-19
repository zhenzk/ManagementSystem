# -*- coding: utf-8 -*-
"""应用配置。密钥与数据库均可通过环境变量覆盖，便于不同环境部署。"""
import os
import secrets
import sys

# 读取环境变量前加载 .env（若存在），便于本地/容器内注入配置（如 REQ_MANAGE_DB_URI）
try:
    from dotenv import load_dotenv
    load_dotenv()
except Exception:
    pass

# app 包位于 <项目>/app，项目根目录为 <项目>
# PyInstaller 单文件打包后（sys.frozen），数据应落在 exe 同级目录而非临时解压目录，
# 否则 data.db 会写到 _MEIPASS 临时目录、重启即丢失。
if getattr(sys, "frozen", False):
    PROJECT_DIR = os.path.dirname(os.path.abspath(sys.executable))
else:
    PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_DB_PATH = os.path.join(PROJECT_DIR, "data.db")


def resolve_secret_key(env_value=None, key_path=None):
    """解析会话签名密钥，绝不回退到公开的硬编码默认值。

    优先级：环境变量 REQ_MANAGE_SECRET_KEY > 本地持久化文件
    （默认 <项目目录>/.secret_key，首次启动生成 32 字节随机值并以
    0600 权限落盘，重启后复用，已登录会话不失效）> 临时随机值
    （文件不可写时，重启后会话失效，但不会用任何人都能查到的
    默认密钥签发会话）。多实例部署请用环境变量统一注入。
    """
    if env_value:
        return env_value
    key_path = key_path or os.path.join(PROJECT_DIR, ".secret_key")
    try:
        with open(key_path, "r", encoding="utf-8") as f:
            existing = f.read().strip()
        if len(existing) >= 32:
            return existing
    except OSError:
        pass
    generated = secrets.token_hex(32)
    try:
        fd = os.open(key_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(generated)
    except OSError:
        pass  # 目录只读：用临时随机值，安全性优先于会话持久
    return generated


def env_flag(name, default=False):
    """解析布尔环境变量：1/true/yes/on 为真，0/false/no/off 为假。

    未设置或无法识别时返回 default，避免拼写错误静默改变安全基线。
    """
    raw = os.environ.get(name)
    if raw is None:
        return default
    value = raw.strip().lower()
    if value in {"1", "true", "yes", "on"}:
        return True
    if value in {"0", "false", "no", "off"}:
        return False
    return default


class Config:
    SECRET_KEY = resolve_secret_key(os.environ.get("REQ_MANAGE_SECRET_KEY"))
    SQLALCHEMY_DATABASE_URI = os.environ.get(
        "REQ_MANAGE_DB_URI", f"sqlite:///{DEFAULT_DB_PATH}"
    )
    # 连接层参数（写锁等待 / 存活探测）在 create_app 中按数据库类型动态设置：
    #   SQLite    -> connect_args={"timeout": 30}（写锁等待）+ pool_pre_ping
    #   PostgreSQL-> connect_args={"connect_timeout": 10} + pool_pre_ping
    # 二者 connect_args 键名不同（sqlite=timeout / pg=connect_timeout），不得混用。
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    # 上传安全：硬性上限 60MB，超过直接 413，避免超大文件挤占内存/磁盘
    MAX_CONTENT_LENGTH = 60 * 1024 * 1024
    # 会话 Cookie 基线（内网 HTTP 环境）
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    # Secure 默认关：内网 HTTP 部署若强制 Secure，浏览器不会回送会话
    # Cookie、登录直接失效。经 HTTPS（或 HTTPS 反代）对外时设
    # REQ_MANAGE_COOKIE_SECURE=1 开启，create_app 每次启动按环境变量
    # 应用到会话与 remember Cookie。
    SESSION_COOKIE_SECURE = False
    REMEMBER_COOKIE_HTTPONLY = True
    REMEMBER_COOKIE_SAMESITE = "Lax"
    REMEMBER_COOKIE_SECURE = False
    APP_TITLE = "数字化需求管理系统"
