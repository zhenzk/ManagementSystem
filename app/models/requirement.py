# -*- coding: utf-8 -*-
from app.extensions import db


class Requirement(db.Model):
    __tablename__ = "requirements"

    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(255), nullable=False)
    description = db.Column(db.Text, nullable=False)
    scene = db.Column(db.Text, default="")          # 应用场景
    expect = db.Column(db.Text, default="")          # 预期效果
    priority = db.Column(db.String(8), default="中")  # 高/中/低
    category = db.Column(db.String(32), default="通用")  # 需求分类（阶段2）
    project_id = db.Column(db.Integer, db.ForeignKey("projects.id"), index=True)  # 所属项目（用于按项目指派审批经理）
    status = db.Column(db.String(16), nullable=False, default="pending")
    submitter_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    factory_id = db.Column(db.Integer, index=True)             # 提交人所属工厂，用于多工厂可见性过滤
    created_at = db.Column(db.String(32), nullable=False)
    reviewed_by = db.Column(db.Integer, db.ForeignKey("users.id"))
    reviewed_at = db.Column(db.String(32))
    reject_reason = db.Column(db.Text)
    deadline = db.Column(db.String(32))              # YYYY-MM-DD
    testing_at = db.Column(db.String(32))
    accepted_by = db.Column(db.Integer, db.ForeignKey("users.id"))
    accepted_at = db.Column(db.String(32))
    acceptance_note = db.Column(db.Text)
    close_note = db.Column(db.Text)
    retrospective = db.Column(db.Text)
    completed_at = db.Column(db.String(32))
    closed_at = db.Column(db.String(32))

    # 软删 / 撤回 / 归档
    is_deleted = db.Column(db.Integer, default=0)    # 1=已软删（不物理删除，留审计）
    deleted_at = db.Column(db.String(32))
    withdrawn = db.Column(db.Integer, default=0)     # 1=提交人已撤回（待审撤销）
    archived = db.Column(db.Integer, default=0)      # 1=已归档（冷数据，默认不出现在看板/报表）

    last_reminded_at = db.Column(db.String(32))      # 最近一次逾期催办时间（去重用）

    # 业务编号 / 指派 / 排期
    req_no = db.Column(db.String(32), index=True)     # 业务编号 REQ-YYYYMM-NNNN（展示与沟通用）
    assignee_id = db.Column(db.Integer, db.ForeignKey("users.id"))  # 经理指派的责任人（与认领互补）
    assigned_by = db.Column(db.Integer, db.ForeignKey("users.id"))  # 指派操作人
    assigned_at = db.Column(db.String(32))
    planned_start = db.Column(db.String(32))          # 计划开始日期 YYYY-MM-DD
    planned_end = db.Column(db.String(32))            # 计划完成日期 YYYY-MM-DD

    submitter = db.relationship("User", foreign_keys=[submitter_id], lazy="joined")
    reviewer = db.relationship("User", foreign_keys=[reviewed_by], lazy="joined")
    accepter = db.relationship("User", foreign_keys=[accepted_by], lazy="joined")
    assignee = db.relationship("User", foreign_keys=[assignee_id], lazy="joined")
    assigner = db.relationship("User", foreign_keys=[assigned_by], lazy="joined")
    project = db.relationship(
        "Project", foreign_keys=[project_id], lazy="joined",
        backref=db.backref("requirements", lazy="dynamic"),
    )
    claims = db.relationship("Claim", backref="requirement", cascade="all, delete-orphan")
    subtasks = db.relationship("Subtask", backref="requirement", cascade="all, delete-orphan")
