# -*- coding: utf-8 -*-
"""应用工厂：初始化扩展、建表/种子数据、注册蓝图、注入全局模板变量。"""
import logging
import os
import traceback
from datetime import datetime

from flask import Flask, render_template

from app.config import Config, env_flag
from app.extensions import db, login_manager
from app.models import User
from app.migrations import run_migrations
from app.utils import now_str


def create_app(config=None):
    # 模板与静态资源保持在项目根目录（manage/templates、manage/static）
    base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    app = Flask(__name__,
                template_folder=os.path.join(base, "templates"),
                static_folder=os.path.join(base, "static"))
    app.config.from_object(Config)
    # HTTPS 部署开关：显式 config 传入值优先于环境变量（见下方 update）
    if "REQ_MANAGE_COOKIE_SECURE" in os.environ:
        secure = env_flag("REQ_MANAGE_COOKIE_SECURE")
        app.config["SESSION_COOKIE_SECURE"] = secure
        app.config["REMEMBER_COOKIE_SECURE"] = secure
    if config:
        app.config.update(config)

    # 按数据库类型设置连接层参数（sqlite 与 pg 的 connect_args 键名不同）
    _configure_db_engine_options(app)

    db.init_app(app)
    login_manager.init_app(app)

    @login_manager.user_loader
    def load_user(uid):
        # 会话里的 _user_id 被篡改/损坏（非数字）时按未登录处理，
        # 不要让 int() 抛 ValueError 把每个页面都打成 500。
        try:
            user_id = int(uid)
        except (TypeError, ValueError):
            return None
        return db.session.get(User, user_id)

    # 首次启动：建表 + 补齐旧表字段 + 种子数据
    with app.app_context():
        db.create_all()
        run_migrations()
        _seed_defaults()
        _seed_settings()

    # 旧版附件目录迁移：static/uploads（可被免鉴权直出）→ uploads/（仅认证路由可下载）
    from app.services import attachment_service
    attachment_service.migrate_legacy_uploads(app.logger)

    # CSRF 防护：所有写操作校验会话令牌（可用 TESTING/WTF_CSRF_ENABLED=False 关闭）
    from app import csrf
    app.before_request(csrf.protect)

    # 安全响应头基线：防 MIME 嗅探、点击劫持与 Referer 泄漏，关掉用不到的
    # 浏览器能力。用 setdefault，视图/反代已显式设置的头不覆盖。不加 CSP：
    # 模板含内联脚本/样式，未逐页梳理前强加会打挂页面；不加 HSTS：内网
    # HTTP 部署常见，强加会让 http 访问被浏览器升级后连不上。
    @app.after_request
    def _security_headers(resp):
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        resp.headers.setdefault("Referrer-Policy", "same-origin")
        resp.headers.setdefault(
            "Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        return resp

    from app.views import auth, requirements, claims, tasks, reports, admin, notifications, pages
    app.register_blueprint(auth.bp)
    app.register_blueprint(requirements.bp)
    app.register_blueprint(claims.bp)
    app.register_blueprint(tasks.bp)
    app.register_blueprint(reports.bp)
    app.register_blueprint(admin.bp)
    app.register_blueprint(notifications.bp)
    app.register_blueprint(pages.bp)

    from app.models import CATEGORIES
    role_names = {"member": "普通成员", "manager": "项目经理", "admin": "系统管理员"}
    status_names = {"pending": "待经理审核", "approved": "已通过·待认领",
                    "planned": "已排期", "rejected": "已驳回", "in_progress": "进行中",
                    "testing": "测试/验收中", "done": "已完成", "closed": "已关闭"}

    @app.context_processor
    def inject_globals():
        from flask_login import current_user
        from app.services import notification_service as ns
        nav_notifications, nav_unread = [], 0
        if current_user.is_authenticated:
            nav_notifications = ns.recent(current_user.id, 8)
            nav_unread = ns.unread_count(current_user.id)
        return dict(APP_TITLE=Config.APP_TITLE,
                    ROLE_NAMES=role_names, STATUS_NAMES=status_names,
                    PRIORITIES=["高", "中", "低"], CATEGORIES=CATEGORIES,
                    current_user=current_user,
                    now=datetime.now().strftime("%Y-%m-%d"),
                    nav_notifications=nav_notifications,
                    nav_unread=nav_unread,
                    csrf_token=csrf.get_token)

    @app.errorhandler(400)
    def bad_request(e):
        msg = getattr(e, "description", None) or "请求不合法，请刷新页面后重试"
        return render_template("error.html", msg=msg), 400

    @app.errorhandler(403)
    def forbidden(e):
        return render_template("error.html", msg="没有权限执行该操作"), 403

    @app.errorhandler(404)
    def notfound(e):
        return render_template("error.html", msg="页面不存在"), 404

    @app.errorhandler(413)
    def too_large(e):
        return render_template("error.html", msg="上传文件过大（上限 60MB），请压缩或分卷后重试"), 413

    @app.errorhandler(500)
    def server_error(e):
        # 记录完整堆栈，便于运维定位（内网环境不向前端暴露细节）
        app.logger.error("未处理异常: %s\n%s", e, traceback.format_exc())
        # 视图内 flush/commit 失败会让会话处于待回滚状态，先回收避免错误页二次崩溃
        try:
            db.session.rollback()
        except Exception:
            pass
        return render_template("error.html", msg="系统开小差了，请稍后重试或联系管理员"), 500

    # 非测试环境开启文件日志（server.log，滚动保留 3 份）
    if not app.config.get("TESTING"):
        _configure_logging(app, base)

    return app


def _configure_logging(app, base):
    # 测试运行期间不写生产日志，避免污染 server.log
    if os.environ.get("PYTEST_CURRENT_TEST"):
        return
    if app.logger.handlers:
        return
    app.logger.setLevel(logging.INFO)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s")
    sh = logging.StreamHandler()
    sh.setFormatter(fmt)
    app.logger.addHandler(sh)
    try:
        from logging.handlers import RotatingFileHandler
        log_path = os.path.join(base, "server.log")
        fh = RotatingFileHandler(log_path, maxBytes=5 * 1024 * 1024,
                                 backupCount=3, encoding="utf-8")
        fh.setFormatter(fmt)
        app.logger.addHandler(fh)
    except Exception:
        pass


def _seed_defaults():
    from app.models import RoleTag, Factory
    from werkzeug.security import generate_password_hash
    if User.query.count() == 0:
        now = now_str()
        default_factory = Factory.query.first()
        fid = default_factory.id if default_factory else None
        fname = default_factory.name if default_factory else ""
        defaults = [
            ("admin", "admin123", "系统管理员", "admin", "运维"),
            ("manager", "manager123", "项目经理", "manager", "管理"),
        ]
        for username, pwd, name, role, job in defaults:
            u = User(username=username, display_name=name, role=role,
                     job_role=job, active=1, created_at=now,
                     factory_id=fid, factory=fname, force_reset=1,
                     data_scope="all" if role == "admin" else "factory")
            u.set_password(pwd)
            db.session.add(u)
        for tag in ["前端", "后端", "测试", "设计", "运维", "产品"]:
            db.session.add(RoleTag(name=tag))
        db.session.commit()


def _seed_settings():
    """写入系统配置默认值（仅当对应 key 不存在时）。"""
    from app.models import Setting
    defaults = {
        "allow_register": "1",
        "register_default_approver": "0",
        "register_auto_approve": "0",
        "webhook_enabled": "0",
        "webhook_url": "",
        "webhook_type": "wecom",
    }
    for k, v in defaults.items():
        if Setting.query.filter_by(key=k).first() is None:
            db.session.add(Setting(key=k, value=v))
    db.session.commit()


def _migrate():
    # 已迁移至 app.migrations.run_migrations（版本化、可重放）。保留空壳以免遗留引用报错。
    pass


def _configure_db_engine_options(app):
    """按数据库类型动态设置 SQLAlchemy 连接参数。

    SQLite 与 PostgreSQL 的 connect_args 键名不同：
    - SQLite 用 timeout（秒）控制写锁等待；
    - psycopg2 用 connect_timeout（秒），传 timeout 会直接报错。
    """
    uri = app.config.get("SQLALCHEMY_DATABASE_URI", "")
    if uri.startswith("sqlite"):
        app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {
            "connect_args": {"timeout": 30},
            "pool_pre_ping": True,
        }
    else:
        app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {
            "connect_args": {"connect_timeout": 10},
            "pool_pre_ping": True,
        }
