# -*- coding: utf-8 -*-
"""用户与角色标签管理。"""
from app.extensions import db
from app.models import User, RoleTag, Factory
from app.utils import now_str
from werkzeug.security import generate_password_hash


def create_user(username, password, display_name, role, job_role, factory_id=None):
    username = (username or "").strip()
    if not username:
        raise ValueError("用户名不能为空")
    if User.query.filter_by(username=username).first():
        raise ValueError("用户名已存在")
    factory = db.session.get(Factory, factory_id) if factory_id else None
    user = User(
        username=username, display_name=(display_name or "").strip(),
        role=role, job_role=job_role or "", active=1, created_at=now_str(),
        factory_id=factory.id if factory else None,
        factory=factory.name if factory else "",
    )
    user.set_password(password or "123456")
    db.session.add(user)
    db.session.commit()
    return user


def register(employee_id, display_name, factory_id, password):
    """自助注册：工号即登录用户名；默认角色由系统设置决定。"""
    from app.services import settings_service as ss
    employee_id = (employee_id or "").strip()
    display_name = (display_name or "").strip()
    if not employee_id:
        raise ValueError("工号不能为空")
    if not display_name:
        raise ValueError("姓名不能为空")
    if not factory_id:
        raise ValueError("请选择工厂")
    factory = db.session.get(Factory, int(factory_id))
    if not factory:
        raise ValueError("工厂不存在")
    if User.query.filter_by(employee_id=employee_id).first() \
            or User.query.filter_by(username=employee_id).first():
        raise ValueError("该工号已注册")
    role = "manager" if ss.get_bool("register_default_approver") else "member"
    user = User(
        username=employee_id, display_name=display_name, role=role,
        employee_id=employee_id, factory_id=factory.id, factory=factory.name,
        source="self", active=1, created_at=now_str(),
    )
    user.set_password(password or "123456")
    db.session.add(user)
    db.session.commit()
    return user


def set_factory(uid, factory_id):
    user = db.session.get(User, uid)
    if not user:
        raise ValueError("用户不存在")
    factory = db.session.get(Factory, int(factory_id)) if factory_id else None
    user.factory_id = factory.id if factory else None
    user.factory = factory.name if factory else ""
    db.session.commit()
    return user


def toggle_see_all(uid, operator_uid):
    user = db.session.get(User, uid)
    if not user:
        raise ValueError("用户不存在")
    if user.id == operator_uid:
        raise ValueError("不能修改自己的看全部权限")
    user.can_see_all = 1 - user.can_see_all
    db.session.commit()
    return user


def batch_set_see_all(uids, value, operator_uid):
    """批量设置一组用户的 can_see_all（经理批量授权看全部工厂）。

    value: 1 开启 / 0 关闭；operator 不能操作自己；忽略不存在的 id。"""
    value = 1 if value else 0
    changed = 0
    for uid in set(int(u) for u in uids if str(u).isdigit()):
        if uid == operator_uid:
            continue
        u = db.session.get(User, uid)
        if not u:
            continue
        u.can_see_all = value
        changed += 1
    db.session.commit()
    return changed


def toggle_active(uid, operator_uid):
    user = db.session.get(User, uid)
    if not user:
        raise ValueError("用户不存在")
    if user.id == operator_uid:
        raise ValueError("不能禁用自己")
    user.active = 1 - user.active
    db.session.commit()
    return user


def reset_password(uid, new_pwd="123456"):
    user = db.session.get(User, uid)
    if not user:
        raise ValueError("用户不存在")
    user.set_password(new_pwd)
    db.session.commit()
    return user


def add_role_tag(name):
    name = (name or "").strip()
    if not name:
        raise ValueError("名称不能为空")
    tag = RoleTag(name=name)
    db.session.add(tag)
    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        raise ValueError("角色已存在")
    return tag


def delete_role_tag(tag_id):
    """删除一个角色标签（仅影响标签本身，已使用的子任务记录保留原文本）。"""
    tag = db.session.get(RoleTag, tag_id)
    if not tag:
        raise ValueError("标签不存在")
    db.session.delete(tag)
    db.session.commit()
    return True


def change_role(uid, new_role, operator_uid):
    """修改用户角色（管理员专属，不能修改自己以避免误操作锁死）。"""
    user = db.session.get(User, uid)
    if not user:
        raise ValueError("用户不存在")
    if user.id == operator_uid:
        raise ValueError("不能修改自己的角色")
    if new_role not in ("member", "manager", "admin"):
        raise ValueError("无效的角色")
    user.role = new_role
    db.session.commit()
    return user


def set_manager_scope(uid, scope, operator_uid):
    """设置经理的审核范围（管理员专属，不能修改自己以避免误操作锁死）。

    scope: all(审核所有项目) / assigned(仅审核被指派的项目)。
    非经理角色设置无效。"""
    user = db.session.get(User, uid)
    if not user:
        raise ValueError("用户不存在")
    if user.id == operator_uid:
        raise ValueError("不能修改自己的审核范围")
    if user.role != "manager":
        raise ValueError("仅经理可设置审核范围")
    if scope not in ("all", "assigned"):
        raise ValueError("无效的审核范围")
    user.manager_scope = scope
    db.session.commit()
    return user


def update_user(uid, display_name, job_role):
    """编辑用户基本信息（显示名称 / 岗位）。"""
    user = db.session.get(User, uid)
    if not user:
        raise ValueError("用户不存在")
    display_name = (display_name or "").strip()
    if not display_name:
        raise ValueError("显示名称不能为空")
    user.display_name = display_name
    user.job_role = (job_role or "").strip()
    db.session.commit()
    return user
