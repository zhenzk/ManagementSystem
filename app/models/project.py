# -*- coding: utf-8 -*-
"""项目（按项目指派审批经理的维度）。

- 每个项目可指派多名「负责经理」（project_managers 关联表），该项目下的需求由这些经理审核；
- 经理分为两级权限：
  * 审核所有项目（manager_scope='all'）：可审任意项目、查看全部需求；
  * 仅审核指派项目（manager_scope='assigned'）：只能审核/查看「被指派到的项目」下的需求；
- 一个项目的负责经理可以有多人，提交该项目的需求会同时通知这些经理 + 审核所有项目的经理 + 管理员。
"""
from app.extensions import db


# 项目 ↔ 负责经理 多对多关联表
project_managers = db.Table(
    "project_managers",
    db.Column("project_id", db.Integer, db.ForeignKey("projects.id"), primary_key=True),
    db.Column("manager_id", db.Integer, db.ForeignKey("users.id"), primary_key=True),
)

# 项目 ↔ 成员 多对多关联表（普通成员「属于」某项目后可跨厂查看该项目需求）
project_members = db.Table(
    "project_members",
    db.Column("project_id", db.Integer, db.ForeignKey("projects.id"), primary_key=True),
    db.Column("user_id", db.Integer, db.ForeignKey("users.id"), primary_key=True),
)


class Project(db.Model):
    __tablename__ = "projects"

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(32), index=True)
    name = db.Column(db.String(64), nullable=False, index=True)
    description = db.Column(db.Text, default="")
    goal = db.Column(db.Text, default="")
    owner_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    phase = db.Column(db.String(16), default="planning")      # planning/discovery/build/testing/release/ops
    status = db.Column(db.String(16), nullable=False, default="planning")  # planning/active/paused/done/closed
    priority = db.Column(db.String(8), default="中")
    start_date = db.Column(db.String(32))
    end_date = db.Column(db.String(32))
    factory_id = db.Column(db.Integer, index=True)             # 归属工厂（可选，仅用于展示与统计）
    active = db.Column(db.Integer, nullable=False, default=1)  # 1=启用 0=停用
    created_at = db.Column(db.String(32), nullable=False)

    # 多名负责审批经理（多对多）
    managers = db.relationship(
        "User", secondary=project_managers,
        backref="managed_projects", lazy="subquery",
    )
    owner = db.relationship("User", foreign_keys=[owner_id], lazy="joined")
    # 归属成员（多对多）：成员属于该项目后可跨厂查看其需求
    members = db.relationship(
        "User", secondary=project_members,
        backref="member_projects", lazy="subquery",
    )

    @property
    def is_active(self):
        return bool(self.active)

    @property
    def manager_names(self):
        return "、".join(m.display_name for m in self.managers) if self.managers else "未指定"

    @property
    def owner_name(self):
        return self.owner.display_name if self.owner else "未指定"

    @property
    def status_name(self):
        mapping = {
            "planning": "规划中",
            "active": "进行中",
            "paused": "已暂停",
            "done": "已完成",
            "closed": "已关闭",
        }
        return mapping.get(self.status, self.status)

    PHASE_NAMES = {
        "planning": "规划",
        "discovery": "需求澄清",
        "build": "开发构建",
        "testing": "测试验收",
        "release": "发布上线",
        "ops": "运营维护",
    }

    @property
    def phase_name(self):
        return self.PHASE_NAMES.get(self.phase or "planning", self.phase or "规划")

    @property
    def status_badge_class(self):
        """项目状态 → 徽章语义色（规划=灰 进行=蓝 暂停=黄 完成=绿 关闭=暗灰）。"""
        return {
            "planning": "b-pj-planning",
            "active": "b-pj-active",
            "paused": "b-pj-paused",
            "done": "b-pj-done",
            "closed": "b-pj-closed",
        }.get(self.status, "b-pj-planning")

    @property
    def member_names(self):
        return "、".join(m.display_name for m in self.members) if self.members else "—"


class ProjectMemberRole(db.Model):
    __tablename__ = "project_member_roles"

    id = db.Column(db.Integer, primary_key=True)
    project_id = db.Column(db.Integer, db.ForeignKey("projects.id"), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    role_name = db.Column(db.String(32), nullable=False, default="成员")

    project = db.relationship("Project", foreign_keys=[project_id], backref=db.backref("member_roles", cascade="all, delete-orphan", lazy="selectin"))
    user = db.relationship("User", foreign_keys=[user_id], lazy="joined")


class ProjectMilestone(db.Model):
    __tablename__ = "project_milestones"

    id = db.Column(db.Integer, primary_key=True)
    project_id = db.Column(db.Integer, db.ForeignKey("projects.id"), nullable=False, index=True)
    name = db.Column(db.String(128), nullable=False)
    description = db.Column(db.Text, default="")
    target_date = db.Column(db.String(32))
    status = db.Column(db.String(16), nullable=False, default="planned")  # planned/doing/done
    owner_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    created_at = db.Column(db.String(32), nullable=False)

    project = db.relationship("Project", foreign_keys=[project_id], backref=db.backref("milestones", cascade="all, delete-orphan", lazy="selectin"))
    owner = db.relationship("User", foreign_keys=[owner_id], lazy="joined")
