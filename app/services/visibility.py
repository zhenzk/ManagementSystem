# -*- coding: utf-8 -*-
"""可见性中枢（多工厂 + 项目 + 经理审核范围）：唯一判断「某用户能看哪些需求」的地方。

规则：
- admin / 审核所有项目的经理(all)：看全部工厂 → 返回 None（不过滤工厂）。
- 仅审核指派项目的经理(assigned)：看「本工厂 ∪ 被指派到的项目」（跨工厂指派的项目也可见），但
  也只有这些被指派项目的需求可被其审核。
- member（工厂角色）：只看本工厂。
"""
from sqlalchemy import or_

from app.models import User, Project

ROLE_SEES_ALL = ("admin", "manager")


def _sees_all(user):
    """是否看全部工厂（不受工厂维度限制）。"""
    if user is None or not getattr(user, "is_authenticated", False):
        return False
    # admin 或「审核所有项目」的经理都看全部工厂
    return bool(getattr(user, "reviews_all_projects", False))


def assigned_project_ids(user):
    """该经理被指派为负责审批经理的项目 id 集合（含启用与停用，避免指派后停用导致需求卡死）；
    非经理返回空集合。结果缓存在 user 对象上，减少单次请求内的重复查询。"""
    if user is None or user.role != "manager":
        return set()
    cached = getattr(user, "_apids", None)
    if cached is not None:
        return cached
    ids = {p.id for p in user.managed_projects}
    try:
        user._apids = ids
    except Exception:
        pass
    return ids


def member_project_ids(user):
    """该用户以「成员」身份归属的项目 id 集合（跨厂可见其内容）。
    非成员返回空集合；结果缓存在 user 对象上。"""
    if user is None or not getattr(user, "is_authenticated", False):
        return set()
    cached = getattr(user, "_mpids", None)
    if cached is not None:
        return cached
    ids = {p.id for p in user.member_projects}
    try:
        user._mpids = ids
    except Exception:
        pass
    return ids


def visible_factory_ids(user):
    """返回该用户可见的工厂 id 列表；None 表示看全部（不过滤）。"""
    if user is None or not getattr(user, "is_authenticated", False):
        return []
    if _sees_all(user):
        return None
    # 经理为成员开启的「看全部工厂」仍生效（含被临时授权看全部的场景）
    if getattr(user, "can_see_all", 0):
        return None
    # 未分配工厂的用户只能看到「无工厂」需求（兼容历史数据）
    return [user.factory_id] if user.factory_id is not None else [None]


def can_view_requirement(user, req):
    """该用户能否查看某条需求（越权返回 False）。"""
    if req is None:
        return False
    if _sees_all(user):
        return True
    # 以成员身份归属某项目 → 跨厂可见该项目需求（即便不在本工厂）
    mpids = member_project_ids(user)
    if mpids and req.project_id in mpids:
        return True
    # 仅审核指派项目的经理：本工厂 ∪ 被指派项目（跨工厂也算）
    if user.role == "manager" and user.manager_scope == "assigned":
        fids = visible_factory_ids(user)
        if fids is None:
            return True
        if req.factory_id in fids:
            return True
        if req.project_id in assigned_project_ids(user):
            return True
        return False
    fids = visible_factory_ids(user)
    if fids is None:
        return True
    return req.factory_id in fids
