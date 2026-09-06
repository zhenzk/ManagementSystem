# -*- coding: utf-8 -*-
"""ORM 模型聚合导出。列名/类型与历史 database.py 的 schema 完全一致，
因此已有的 data.db 可被 SQLAlchemy 直接复用（create_all 仅补缺失表）。"""
from app.models.user import User
from app.models.log import LoginLog, OpLog, RoleTag
from app.models.requirement import Requirement
from app.models.claims import Claim
from app.models.subtasks import Subtask
from app.models.notification import Notification
from app.models.setting import Setting
from app.models.factory import Factory
from app.models.comment import Comment
from app.models.attachment import Attachment
from app.models.req_template import RequisitionTemplate
from app.models.project import Project, ProjectMemberRole, ProjectMilestone

__all__ = ["User", "LoginLog", "OpLog", "RoleTag", "Requirement", "Claim",
           "Subtask", "Notification", "Setting", "Factory", "Comment",
           "Attachment", "RequisitionTemplate", "Project", "ProjectMemberRole",
           "ProjectMilestone"]

# 需求分类（固定枚举，供表单与筛选复用）
CATEGORIES = ["通用", "设备", "工艺", "质量", "IT系统", "安全", "物料", "其他"]
