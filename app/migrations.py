# -*- coding: utf-8 -*-
"""版本化数据库迁移：替代手写 _migrate 的脆弱 ALTER。

每次结构变更只需：
1. 在 CURRENT_VERSION 自增；
2. 在 _ensure_columns 中补充新表的 ALTER（新表由 create_all 建，只需补旧表的列）。
迁移记录存于 schema_migrations 表，可安全重放、不会重复执行。

当前版本 v12
- v1 多工厂：users(factory_id/can_see_all)、requirements(factory_id)、播种默认工厂
- v2 协作+可靠性：
  * 新表 comments / attachments（由 create_all 自动建）
  * requirements(is_deleted/deleted_at/withdrawn)
  * users(security_question/security_answer/force_reset/failed_attempts/locked_until)
- v3 事业部推广（阶段2）：
  * 新表 req_templates（需求模板，由 create_all 自动建）
  * requirements(category, last_reminded_at)
- v4 按项目分派经理 + 经理权限分级：
  * 新表 projects（由 create_all 自动建）
  * requirements(project_id)
  * users(manager_level)  // senior(大权限)/normal(小权限)，默认 senior 兼容旧数据
- v5 经理审核范围重构（去掉"大/小权限"命名，支持项目多经理）：
  * users.manager_level 改名为 manager_scope（all=审核所有项目 / assigned=仅审核指派项目；
    senior→all、normal→assigned），旧列删除；
  * projects.manager_id（单列）改为 project_managers 关联表（多对多），旧 manager_id 写入关联表后删除；
  * 审核/可见逻辑统一为：all 经理审+看全部，assigned 经理仅限被指派项目。
- v6 项目级成员权限 + 需求归档：
  * 新表 project_members（成员归属项目，由 create_all 自动建）;
  * requirements(archived)  // 1=已归档（冷数据，默认不出现在看板/报表）。
- v7 用户组织/权限补强：
  * users(dept_name, title, manager_user_id, employment_status, data_scope)
  * 用 data_scope 统一表达数据可见范围（兼容旧 can_see_all / 角色逻辑）。
- v8 项目实体升级：
  * projects(code, goal, owner_id, status, priority, start_date, end_date)
- v9 需求状态机首版扩展：
  * requirements(testing_at, closed_at)
  * 状态扩展为 planned / testing / closed（兼容旧流程）。
- v10 子任务执行层增强：
  * subtasks(reviewer_id, priority, blocked_reason, estimate_hours, actual_hours)
  * 状态扩展为 blocked / testing / done。
- v11 验收关闭闭环首版：
  * requirements(accepted_by, accepted_at, acceptance_note, close_note, retrospective)
  * testing 状态支持验收打回或关闭时记录说明。
- v12 项目成员角色与里程碑首版：
  * projects(phase)
  * 新表 project_member_roles、project_milestones。
- v13 调度与指派（经理派活）：
  * requirements(req_no)                    // 业务编号 REQ-YYYYMM-NNNN，存量数据按创建月回填
  * requirements(assignee_id, assigned_by, assigned_at)  // 经理指派责任人（与认领互补）
  * requirements(planned_start, planned_end)             // 需求排期计划起止日期
- v14 密保答案安全加固：
  * users.security_answer 由明文改为 SHA-256 哈希（存量明文一次性回填哈希化）。
"""
from sqlalchemy import inspect as sa_inspect, text

from app.extensions import db
from app.utils import now_str

CURRENT_VERSION = 14


def _ensure_columns():
    insp = sa_inspect(db.engine)

    # users 补齐列
    ucols = {c["name"] for c in insp.get_columns("users")}
    user_cols = {
        "factory_id": "INTEGER",
        "can_see_all": "INTEGER DEFAULT 0",
        "security_question": "VARCHAR(128) DEFAULT ''",
        "security_answer": "VARCHAR(128) DEFAULT ''",
        "force_reset": "INTEGER DEFAULT 0",
        "failed_attempts": "INTEGER DEFAULT 0",
        "locked_until": "VARCHAR(32)",
        "manager_scope": "VARCHAR(16) DEFAULT 'all'",
        "dept_name": "VARCHAR(64) DEFAULT ''",
        "title": "VARCHAR(64) DEFAULT ''",
        "manager_user_id": "INTEGER",
        "employment_status": "VARCHAR(16) DEFAULT 'active'",
        "data_scope": "VARCHAR(16) DEFAULT 'factory'",
    }
    for col, ddl in user_cols.items():
        if col not in ucols:
            with db.engine.begin() as conn:
                conn.execute(text(f"ALTER TABLE users ADD COLUMN {col} {ddl}"))

    # requirements 补齐列
    rcols = {c["name"] for c in insp.get_columns("requirements")}
    req_cols = {
        "archived": "INTEGER DEFAULT 0",
        "testing_at": "VARCHAR(32)",
        "closed_at": "VARCHAR(32)",
        "accepted_by": "INTEGER",
        "accepted_at": "VARCHAR(32)",
        "acceptance_note": "TEXT",
        "close_note": "TEXT",
        "retrospective": "TEXT",
        "req_no": "VARCHAR(32)",
        "assignee_id": "INTEGER",
        "assigned_by": "INTEGER",
        "assigned_at": "VARCHAR(32)",
        "planned_start": "VARCHAR(32)",
        "planned_end": "VARCHAR(32)",
    }
    for col, ddl in req_cols.items():
        if col not in rcols:
            with db.engine.begin() as conn:
                conn.execute(text(f"ALTER TABLE requirements ADD COLUMN {col} {ddl}"))

    # projects 补齐列
    pcols = {c["name"] for c in insp.get_columns("projects")}
    proj_cols = {
        "code": "VARCHAR(32)",
        "goal": "TEXT DEFAULT ''",
        "owner_id": "INTEGER",
        "phase": "VARCHAR(16) DEFAULT 'planning'",
        "status": "VARCHAR(16) DEFAULT 'planning'",
        "priority": "VARCHAR(8) DEFAULT '中'",
        "start_date": "VARCHAR(32)",
        "end_date": "VARCHAR(32)",
    }
    for col, ddl in proj_cols.items():
        if col not in pcols:
            with db.engine.begin() as conn:
                conn.execute(text(f"ALTER TABLE projects ADD COLUMN {col} {ddl}"))

    # subtasks 补齐列
    scols = {c["name"] for c in insp.get_columns("subtasks")}
    sub_cols = {
        "reviewer_id": "INTEGER",
        "priority": "VARCHAR(8) DEFAULT '中'",
        "blocked_reason": "TEXT DEFAULT ''",
        "estimate_hours": "FLOAT DEFAULT 0",
        "actual_hours": "FLOAT DEFAULT 0",
    }
    for col, ddl in sub_cols.items():
        if col not in scols:
            with db.engine.begin() as conn:
                conn.execute(text(f"ALTER TABLE subtasks ADD COLUMN {col} {ddl}"))


def _migrate_v5_data():
    """v4→v5 数据迁移：经理等级重命名 + 项目单列经理改为多对多。"""
    insp = sa_inspect(db.engine)
    ucols = {c["name"] for c in insp.get_columns("users")}
    pcols = {c["name"] for c in insp.get_columns("projects")}

    # 1) manager_level -> manager_scope（senior->all, normal->assigned）
    if "manager_level" in ucols:
        with db.engine.begin() as conn:
            conn.execute(text(
                "UPDATE users SET manager_scope='assigned' WHERE manager_level='normal'"))
            conn.execute(text("ALTER TABLE users DROP COLUMN manager_level"))

    # 2) projects.manager_id -> project_managers 关联表
    if "manager_id" in pcols:
        with db.engine.begin() as conn:
            conn.execute(text(
                "INSERT INTO project_managers (project_id, manager_id) "
                "SELECT id, manager_id FROM projects WHERE manager_id IS NOT NULL"))
            # 兼容不同数据库：PostgreSQL / SQLite 删除列语法一致
            conn.execute(text("ALTER TABLE projects DROP COLUMN manager_id"))


def _seed_factories_and_link():
    from app.models import Factory, User, Requirement

    if Factory.query.count() == 0:
        db.session.add(Factory(name="默认工厂", code="DEFAULT", created_at=now_str()))
        db.session.commit()

    for u in User.query.filter(User.factory_id.is_(None)).all():
        f = Factory.query.filter_by(name=u.factory).first() if u.factory else None
        if f is None:
            f = Factory.query.first()
        u.factory_id = f.id
        if not u.factory:
            u.factory = f.name
        if not getattr(u, "employment_status", None):
            u.employment_status = "active" if getattr(u, "active", 1) else "inactive"
        if getattr(u, "job_role", None) and not getattr(u, "title", None):
            u.title = u.job_role
    for u in User.query.all():
        # 兼容旧权限：管理员/看全部->all，经理默认本工厂；否则保留已配置 data_scope。
        if u.role == "admin" or getattr(u, "can_see_all", 0):
            u.data_scope = "all"
        elif not getattr(u, "data_scope", None):
            u.data_scope = "factory"
    db.session.commit()

    default_fid = Factory.query.first().id
    for r in Requirement.query.filter(Requirement.factory_id.is_(None)).all():
        sub = db.session.get(User, r.submitter_id)
        r.factory_id = sub.factory_id if sub and sub.factory_id else default_fid
    db.session.commit()

    # 项目实体兼容：旧数据补 status/priority/owner
    from app.models import Project
    for p in Project.query.all():
        if not getattr(p, 'status', None):
            p.status = 'active' if getattr(p, 'active', 1) else 'paused'
        if not getattr(p, 'phase', None):
            p.phase = 'build' if getattr(p, 'active', 1) else 'planning'
        if not getattr(p, 'priority', None):
            p.priority = '中'
        if not getattr(p, 'owner_id', None) and p.managers:
            p.owner_id = p.managers[0].id
    db.session.commit()


def _backfill_req_no():
    """v13 数据迁移：为存量需求回填业务编号 REQ-YYYYMM-NNNN（取创建月 + 自增 id）。"""
    from app.models import Requirement

    for r in Requirement.query.filter(Requirement.req_no.is_(None)).all():
        month = (r.created_at or now_str())[:7].replace("-", "")
        r.req_no = f"REQ-{month}-{r.id:04d}"
    db.session.commit()


def _hash_legacy_security_answers():
    """v14 数据迁移：把存量明文密保答案一次性哈希化（已是 64 位十六进制的跳过）。"""
    from app.models import User
    from app.utils import hash_security_answer, is_security_answer_hash

    for u in User.query.filter(User.security_answer.isnot(None),
                               User.security_answer != "").all():
        if not is_security_answer_hash(u.security_answer):
            u.security_answer = hash_security_answer(u.security_answer)
    db.session.commit()


def run_migrations():
    with db.engine.begin() as conn:
        conn.execute(text(
            "CREATE TABLE IF NOT EXISTS schema_migrations (version INTEGER PRIMARY KEY)"))
    applied = [row[0] for row in
               db.session.execute(text("SELECT version FROM schema_migrations")).all()]
    if CURRENT_VERSION not in applied:
        _ensure_columns()
        _migrate_v5_data()
        _seed_factories_and_link()
        _backfill_req_no()
        _hash_legacy_security_answers()
        db.session.execute(
            text("INSERT INTO schema_migrations (version) VALUES (:v)"), {"v": CURRENT_VERSION})
        db.session.commit()
