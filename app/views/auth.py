# -*- coding: utf-8 -*-
from flask import Blueprint, render_template, request, redirect, url_for, flash, session
from flask_login import login_user, logout_user, current_user, login_required

from app.services import auth_service, user_service
from app.services import settings_service as ss
from app.models import Factory, User
from app.extensions import db
from app.utils import now_str

bp = Blueprint("auth", __name__, url_prefix="")


@bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("requirements.dashboard"))
    allow_register = ss.get_bool("allow_register", True)
    if request.method == "POST":
        res = auth_service.login_attempt(
            request.form.get("username", ""), request.form.get("password", ""))
        if res["ok"]:
            user = res["user"]
            login_user(user)
            lid = auth_service.record_login(user, request.headers.get("User-Agent", ""))
            session["login_log_id"] = lid
            if user.force_reset:
                flash("首次登录请修改密码")
                return redirect(url_for("auth.change_password", next="force"))
            return redirect(url_for("requirements.dashboard"))
        if res["reason"] == "locked":
            until = res.get("until", "")
            flash(f"账号已锁定（至 {until}），请稍后再试或联系管理员重置")
        elif res["reason"] == "disabled":
            flash("该账号已被禁用，请联系管理员")
        elif res["reason"] == "bad_password":
            flash(f"用户名或密码错误，还可尝试 {res['left']} 次")
        else:
            flash("用户名或密码错误，或账号已被禁用")
    return render_template("login.html", allow_register=allow_register)


@bp.route("/forgot_password", methods=["GET", "POST"])
def forgot_password():
    if current_user.is_authenticated:
        return redirect(url_for("requirements.dashboard"))
    step = request.args.get("step", "ask")
    username = (request.form.get("username", "") or request.args.get("username", "")).strip()
    user = User.query.filter_by(username=username).first() if username else None
    if request.method == "POST":
        if step == "ask":
            if not user:
                flash("用户名不存在")
            elif not user.security_question:
                flash("该账号未设置密保问题，请联系管理员重置密码")
            else:
                return redirect(url_for("auth.forgot_password", step="answer", username=username))
        elif step == "answer":
            if not user:
                flash("用户名不存在")
            elif (request.form.get("answer", "").strip().lower()
                  == (user.security_answer or "").strip().lower()):
                auth_service.reset_by_question(user)
                flash("密保验证通过，密码已重置为 123456，请登录后立即修改")
                return redirect(url_for("auth.login"))
            else:
                flash("密保答案错误")
    question = user.security_question if (user and step == "answer") else ""
    return render_template("forgot_password.html", step=step, username=username, question=question)


@bp.route("/change_password", methods=["GET", "POST"])
@login_required
def change_password():
    force = current_user.force_reset
    if request.method == "POST":
        old = request.form.get("old_password", "")
        new = request.form.get("new_password", "")
        if not current_user.verify_password(old):
            flash("原密码错误")
        elif len(new or "") < 6:
            flash("新密码至少 6 位")
        else:
            current_user.set_password(new)
            current_user.force_reset = 0
            db.session.commit()
            flash("密码已修改")
            if request.args.get("next") == "force":
                return redirect(url_for("requirements.dashboard"))
            return redirect(url_for("auth.change_password"))
    return render_template("change_password.html", force=force)


@bp.route("/set_security", methods=["POST"])
@login_required
def set_security():
    auth_service.set_security(current_user,
                              request.form.get("question", ""),
                              request.form.get("answer", ""))
    flash("密保问题已保存")
    return redirect(url_for("auth.change_password"))


@bp.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for("requirements.dashboard"))
    allow_register = ss.get_bool("allow_register", True)
    factories = Factory.query.order_by(Factory.name).all()
    if request.method == "POST":
        if not allow_register:
            flash("当前已关闭自助注册")
            return redirect(url_for("auth.register"))
        try:
            user_service.register(
                request.form.get("employee_id"),
                request.form.get("display_name"),
                request.form.get("factory_id"),
                request.form.get("password"),
            )
            flash("注册成功，请使用工号登录")
            return redirect(url_for("auth.login"))
        except ValueError as e:
            flash(str(e))
    return render_template("register.html", allow_register=allow_register, factories=factories)


@bp.route("/logout")
def logout():
    lid = session.pop("login_log_id", None)
    if current_user.is_authenticated:
        auth_service.record_logout(current_user, lid)
    logout_user()
    return redirect(url_for("auth.login"))
