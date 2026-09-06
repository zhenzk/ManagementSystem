# -*- coding: utf-8 -*-
from app.extensions import db
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash

ROLE_LABELS = {"member": "普通成员", "manager": "项目经理", "admin": "系统管理员"}


class User(UserMixin, db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(64), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    display_name = db.Column(db.String(64), nullable=False)
    role = db.Column(db.String(16), nullable=False, default="member")  # member/manager/admin
    job_role = db.Column(db.String(64), default="")
    employee_id = db.Column(db.String(32), unique=True)        # 工号（自注册时作为登录用户名）
    dept_name = db.Column(db.String(64), default="")          # 部门
    title = db.Column(db.String(64), default="")              # 岗位名称（组织语义，弱化旧 job_role）
    manager_user_id = db.Column(db.Integer, db.ForeignKey("users.id"))  # 直属上级
    employment_status = db.Column(db.String(16), default="active")      # active/inactive/offboarded
    data_scope = db.Column(db.String(16), default="factory")            # self/project/factory/all
    factory = db.Column(db.String(64), default="")             # 工厂
    source = db.Column(db.String(16), default="seed")          # seed/admin/self
    factory_id = db.Column(db.Integer)                         # 所属工厂（FK 语义，不强制 DB 级约束以简化迁移）
    can_see_all = db.Column(db.Integer, nullable=False, default=0)  # 经理指定后可看全部工厂需求
    manager_scope = db.Column(db.String(16), default="all")  # all(审核所有项目) / assigned(仅审核被指派项目)
    active = db.Column(db.Integer, nullable=False, default=1)
    created_at = db.Column(db.String(32), nullable=False)

    # 密码自助与加固
    security_question = db.Column(db.String(128), default="")   # 密保问题
    security_answer = db.Column(db.String(128), default="")     # 密保答案（小写脱敏存储）
    force_reset = db.Column(db.Integer, default=0)              # 1=首次登录强制改密
    failed_attempts = db.Column(db.Integer, default=0)          # 连续失败次数
    locked_until = db.Column(db.String(32))                     # 锁定时的时间戳，空=未锁

    @property
    def is_active(self):
        # 覆盖 UserMixin 默认（恒 True），使禁用账号无法登录
        return bool(self.active)

    @property
    def role_name(self):
        return ROLE_LABELS.get(self.role, self.role)

    @property
    def reviews_all_projects(self):
        """审核所有项目的经理 / 管理员：可审任意项目、看全部需求。
        manager_scope 未设置(None)按 'all' 兼容历史数据。"""
        return self.role == "admin" or (self.role == "manager"
                                        and (self.manager_scope or "all") == "all")

    @property
    def data_scope_name(self):
        mapping = {
            "self": "仅本人",
            "project": "本项目",
            "factory": "本工厂",
            "all": "全部数据",
        }
        return mapping.get(self.data_scope or "factory", self.data_scope or "factory")

    def set_password(self, raw):
        self.password_hash = generate_password_hash(raw)

    def verify_password(self, raw):
        return check_password_hash(self.password_hash, raw)
