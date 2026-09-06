# -*- coding: utf-8 -*-
"""可见性中枢（数据范围 + 多工厂 + 项目 + 经理审核范围）：唯一判断「某用户能看哪些需求」的地方。

规则：
- admin / data_scope=all / can_see_all：看全部需求；
- data_scope=self：只看自己提交、认领或负责子任务的需求；
- data_scope=project：看 self 范围 + 自己归属/负责审批的项目需求；
- data_scope=factory：看本工厂需求 + 自己归属/负责审批的项目需求；
- manager_scope 只表达“审核范围”，不再替代 data_scope；需要看全部数据应配置 data_scope=all。
"""
from sqlalchemy import or_

from app.models import User, Project, Claim, Subtask
from app.services import user_service

ROLE_SEES_ALL = ("admin", "manager")


def _data_scope(user):
    """统一读取 data_scope，兼容旧字段。"""
    if user is None or not getattr(user, "is_authenticated", False):
        return "none"
    return user_service.normalize_data_scope(user)


def _sees_all(user):
    """是否看全部数据。"""
    if user is None or not getattr(user, "is_authenticated", False):
        return False
    return _data_scope(user) == "all"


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
    """返回该用户可见的工厂 id 列表；None 表示看全部；[] 表示不按工厂授权。

    注意：项目范围/本人范围不等价于工厂范围，调用方需要再叠加项目/本人条件。
    """
    if user is None or not getattr(user, "is_authenticated", False):
        return []
    scope = _data_scope(user)
    if scope == "all":
        return None
    if scope != "factory":
        return []
    # 未分配工厂的用户只能看到「无工厂」需求（兼容历史数据）
    return [user.factory_id] if user.factory_id is not None else [None]


def can_view_requirement(user, req):
    """该用户能否查看某条需求（越权返回 False）。"""
    if req is None or user is None or not getattr(user, "is_authenticated", False):
        return False
    scope = _data_scope(user)
    if scope == "all":
        return True

    # 本人范围：自己提交、自己认领、自己负责子任务。
    if req.submitter_id == user.id:
        return True
    if any(c.user_id == user.id for c in getattr(req, "claims", []) or []):
        return True
    if any(s.assignee_id == user.id or s.reviewer_id == user.id for s in getattr(req, "subtasks", []) or []):
        return True

    if scope == "self":
        return False

    # 项目范围：归属项目成员/负责经理可见对应项目需求。
    pids = member_project_ids(user) | assigned_project_ids(user)
    if pids and req.project_id in pids:
        return True

    if scope == "project":
        return False

    # 工厂范围：本工厂需求 + 上面的本人/项目范围。
    if scope == "factory":
        fids = visible_factory_ids(user)
        if fids is None:
            return True
        return req.factory_id in fids

    return False
