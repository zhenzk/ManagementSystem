# -*- coding: utf-8 -*-
"""企业级可用性专项测试：并发、容错、安全转义、输入校验、规模保护。

全部用临时/内存库，不触碰生产 data.db。
"""
import io
import threading

import pytest
from sqlalchemy import text

from app import create_app
from app.extensions import db
from app.models import User, Requirement, Factory
from app.services import requirement_service as rs, auth_service
from app.services import requirement_repo as rq
from app.utils import hbar_svg, donut_svg


def _make_file_app(tmp_path, **over):
    cfg = {
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": f"sqlite:///{tmp_path / 'ent.db'}",
        "SECRET_KEY": "t",
    }
    cfg.update(over)
    app = create_app(cfg)
    with app.app_context():
        if not Factory.query.first():
            f = Factory(name="测试厂", code="T", created_at="2026-01-01 00:00:00")
            db.session.add(f)
            db.session.commit()
        if not User.query.filter_by(username="member").first():
            m = User(username="member", display_name="成员", role="member",
                     active=1, created_at="2026-01-01 00:00:00",
                     factory_id=Factory.query.first().id,
                     factory=Factory.query.first().name)
            m.set_password("pwd")
            db.session.add(m)
            db.session.commit()
    return app


# --------------------------------------------------------------------------- #
# 1. 并发：多用户同时写不应出现 database is locked
# --------------------------------------------------------------------------- #
def test_wal_enabled_on_file_db(tmp_path):
    app = _make_file_app(tmp_path)
    with app.app_context():
        mode = db.session.execute(text("PRAGMA journal_mode")).scalar()
        assert mode.lower() == "wal", f"文件库未启用 WAL，当前: {mode}"


def test_concurrent_writes_no_lock(tmp_path):
    app = _make_file_app(tmp_path)
    errors = []
    n = 25

    def worker(i):
        try:
            with app.app_context():
                u = User.query.filter_by(username="member").first()
                rs.create_requirement(u, {"title": f"并发需求-{i}"})
        except Exception as e:  # noqa: BLE001
            errors.append(repr(e))

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert not errors, f"并发写入出现错误: {errors}"
    with app.app_context():
        assert Requirement.query.count() == n, "并发提交数不一致，存在丢失写入"


# --------------------------------------------------------------------------- #
# 2. 容错：未捕获异常返回友好 500 页，而非裸栈
# --------------------------------------------------------------------------- #
def test_server_error_handler():
    app = create_app({
        "TESTING": False,
        "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
        "SECRET_KEY": "t",
        "PROPAGATE_EXCEPTIONS": False,
    })

    @app.route("/_boom")
    def _boom():
        raise RuntimeError("boom-test")

    client = app.test_client()
    resp = client.get("/_boom")
    assert resp.status_code == 500
    assert "系统开小差" in resp.get_data(as_text=True)
    assert "boom-test" not in resp.get_data(as_text=True)  # 不向前端泄露细节


def test_healthz_public_ok():
    app = create_app({
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
        "SECRET_KEY": "t",
    })
    resp = app.test_client().get("/healthz")
    assert resp.status_code == 200
    assert resp.get_json() == {"status": "ok"}


def test_showcase_public_ok():
    app = create_app({
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
        "SECRET_KEY": "t",
    })
    resp = app.test_client().get("/showcase")
    text = resp.get_data(as_text=True)
    assert resp.status_code == 200
    assert "ReqManage" in text
    assert "项目介绍" in text or "Showcase" in text


# --------------------------------------------------------------------------- #
# 3. 安全：用户输入经 SVG 渲染时必须转义（阻断 XSS）
# --------------------------------------------------------------------------- #
def test_svg_label_escaped():
    evil = "<script>alert(1)</script>"
    svg = hbar_svg([{"label": evil, "value": 3, "color": "#000"}])
    assert "<script>" not in svg
    assert "&lt;script&gt;" in svg

    svg2 = donut_svg([{"value": 1, "color": "#000"}],
                     center_value=evil, center_label=evil)
    assert "<script>" not in svg2
    assert "&lt;script&gt;" in svg2


# --------------------------------------------------------------------------- #
# 4. 上传：超过上限直接 413
# --------------------------------------------------------------------------- #
def test_upload_too_large_returns_413(tmp_path):
    app = _make_file_app(tmp_path, MAX_CONTENT_LENGTH=1024)
    with app.app_context():
        m = User.query.filter_by(username="member").first()
        r = rs.create_requirement(m, {"title": "附件需求"})
        mid, rid = m.id, r.id
    with app.test_client() as c:
        with c.session_transaction() as sess:
            sess["_user_id"] = str(mid)
        data = {"file": (io.BytesIO(b"a" * 2000), "big.txt")}
        resp = c.post(f"/req/{rid}/attachment", data=data,
                      content_type="multipart/form-data")
        assert resp.status_code == 413


# --------------------------------------------------------------------------- #
# 5. 输入校验：标题/截止日期
# --------------------------------------------------------------------------- #
def test_create_requirement_validation(tmp_path):
    app = _make_file_app(tmp_path)
    with app.app_context():
        m = User.query.filter_by(username="member").first()
        # 空标题
        with pytest.raises(rs.RequirementError):
            rs.create_requirement(m, {"title": "   "})
        # 标题过长
        with pytest.raises(rs.RequirementError):
            rs.create_requirement(m, {"title": "x" * 201})
        # 非法日期格式
        with pytest.raises(rs.RequirementError):
            rs.create_requirement(m, {"title": "正常", "deadline": "13/01/2026"})
        # 不存在的日期
        with pytest.raises(rs.RequirementError):
            rs.create_requirement(m, {"title": "正常", "deadline": "2026-13-40"})
        # 合法日期通过
        r = rs.create_requirement(m, {"title": "正常", "deadline": "2026-12-31"})
        assert r.deadline == "2026-12-31"


# --------------------------------------------------------------------------- #
# 6. 规模保护：看板列上限 + 真实总数
# --------------------------------------------------------------------------- #
def test_boards_column_cap(tmp_path):
    app = _make_file_app(tmp_path)
    with app.app_context():
        m = User.query.filter_by(username="member").first()
        for i in range(150):
            rs.create_requirement(m, {"title": f"需求-{i}"})
        lists = rq.boards_lists(m)
        assert lists["totals"]["collect"] == 150
        assert lists["cap"] == 100
        assert len(lists["collect"]) == 100  # 仅取最近 100 条


# --------------------------------------------------------------------------- #
# 7. 登录防暴破：连续失败锁定
# --------------------------------------------------------------------------- #
def test_login_lockout(tmp_path):
    app = _make_file_app(tmp_path)
    with app.app_context():
        u = User(username="locky", display_name="锁测", role="member",
                 active=1, created_at="2026-01-01 00:00:00",
                 factory_id=Factory.query.first().id, factory="测试厂")
        u.set_password("right")
        db.session.add(u)
        db.session.commit()

        for _ in range(5):
            res = auth_service.login_attempt("locky", "wrong")
        assert res["reason"] == "locked"

        # 锁定期间即使密码正确也被拒
        res2 = auth_service.login_attempt("locky", "right")
        assert res2["reason"] == "locked"

        # 管理员重置后恢复
        u.locked_until = None
        u.failed_attempts = 0
        db.session.commit()
        res3 = auth_service.login_attempt("locky", "right")
        assert res3["ok"] is True
