# -*- coding: utf-8 -*-
"""需求核心业务逻辑：集中的状态机 + 审批/认领/协同/子任务/完成。

设计原则：
- 每个公开方法都是一个「原子业务动作」：先做权限与状态校验，再改对象，写审计日志，
  最后统一提交；任何校验失败抛 RequirementError，调用方（视图）只负责 flash 提示。
- 需求状态流转集中在此文件定义（REQ_TRANSITIONS），杜绝散落各处的隐式 UPDATE。
- 所有写操作都在同一事务中，异常自动回滚，保证数据一致。
"""
import re
from datetime import datetime

from app.extensions import db
from app.models import Requirement, Claim, Subtask, Project
from app.services.visibility import assigned_project_ids
from app.utils import now_str, audit
from app.services import notification_service as ns
from app.services import settings_service as ss


# 角色常量
ROLE_MANAGER = ("manager", "admin")

# 输入约束
TITLE_MAX = 200
_DEADLINE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

# 需求状态集合
REQ_STATES = {"pending", "approved", "rejected", "in_progress", "done"}

# 需求状态机：当前状态 -> 允许触发的动作集合
#   pending(待经理审核) --approve--> approved(已通过·入池)
#                       --reject--> rejected(已驳回)
#   approved(已通过)     --start---> in_progress(首个主认领触发)
#   rejected(已驳回)     --resubmit-> pending(提交人修改后重提)
#   in_progress(进行中)  --finish--> done(完成)
#   done                 (终态)
REQ_TRANSITIONS = {
    "pending": {"approve", "reject"},
    "approved": {"start"},
    "rejected": {"resubmit"},
    "in_progress": {"finish"},
    "done": set(),
}


class RequirementError(Exception):
    """业务校验失败。code 用于视图决定 HTTP 行为（默认 400）。"""

    def __init__(self, message, code=400):
        super().__init__(message)
        self.message = message
        self.code = code


def can_transition(state, action):
    return action in REQ_TRANSITIONS.get(state, set())


def can_review_requirement(actor, requirement):
    """审批权限判定（按项目 + 经理审核范围）：

    - admin：恒可；
    - 审核所有项目的经理(all)：恒可；
    - 仅审核指派项目的经理(assigned)：仅能审核「被指派到的项目」下的需求；
      无项目归属、或项目不在其被指派列表中的需求，不可由其审核；
    - 普通成员：不可。
    """
    if actor.role == "admin":
        return True
    if actor.role == "manager":
        if getattr(actor, "manager_scope", "all") == "all":
            return True
        return bool(requirement.project_id
                    and requirement.project_id in assigned_project_ids(actor))
    return False


def require(cond, message, code=400):
    if not cond:
        raise RequirementError(message, code)


def _validate_deadline(dl):
    """校验截止日期：可选；若提供须为合法 YYYY-MM-DD。"""
    if not dl:
        return
    if not _DEADLINE_RE.match(dl):
        raise RequirementError("截止日期格式应为 YYYY-MM-DD", 400)
    try:
        datetime.strptime(dl, "%Y-%m-%d")
    except ValueError:
        raise RequirementError("截止日期不合法", 400)


# --------------------------------------------------------------------------- #
# 需求提报 / 重提
# --------------------------------------------------------------------------- #
def create_requirement(actor, fields):
    title = (fields.get("title") or "").strip()
    require(title, "需求标题不能为空", 400)
    require(len(title) <= TITLE_MAX, f"需求标题过长（最多 {TITLE_MAX} 字）", 400)
    try:
        deadline = fields.get("deadline") or None
        _validate_deadline(deadline)

        # 项目归属：仅接受存在且启用的项目
        project = None
        pid = fields.get("project_id") or None
        if pid:
            project = db.session.get(Project, int(pid))
            require(project and project.is_active, "所选项目不存在或已停用", 400)

        r = Requirement(
            title=title,
            description=(fields.get("description") or "").strip(),
            scene=fields.get("scene", "") or "",
            expect=fields.get("expect", "") or "",
            priority=fields.get("priority", "中"),
            category=fields.get("category", "通用") or "通用",
            project_id=project.id if project else None,
            status="pending",
            submitter_id=actor.id,
            factory_id=actor.factory_id,
            created_at=now_str(),
            deadline=deadline,
        )
        db.session.add(r)
        audit(actor, "提交需求", title)
        # 管理员开启“自动审批”且提交人本身无审批权时，提交即自动通过
        auto_approve = ss.get_bool("register_auto_approve") and actor.role not in ROLE_MANAGER
        if auto_approve:
            r.status = "approved"
            r.reviewed_at = now_str()
            audit(actor, "系统自动审批需求", title)
            ns.notify(actor.id, f"你的需求《{title}》已自动通过，进入需求池",
                      link=f"/req/{r.id}", action="自动审批")
        else:
            ns.notify_project_approvers(
                r,
                f"{actor.display_name} 提交了需求《{title}》，待你审核",
                link=f"/req/{r.id}", action="提交需求", exclude_user_id=actor.id)
        db.session.commit()
        return r
    except RequirementError:
        db.session.rollback()
        raise
    except Exception:
        db.session.rollback()
        raise RequirementError("提交失败，请重试", 500)


def resubmit(requirement, actor, fields):
    require(requirement.status == "rejected", "只有被驳回的需求可以修改后重新提报", 400)
    require(requirement.submitter_id == actor.id, "只有提交人可以修改该需求", 403)
    try:
        requirement.title = (fields.get("title") or "").strip()
        require(requirement.title, "需求标题不能为空", 400)
        require(len(requirement.title) <= TITLE_MAX, f"需求标题过长（最多 {TITLE_MAX} 字）", 400)
        requirement.description = (fields.get("description") or "").strip()
        requirement.scene = fields.get("scene", "") or ""
        requirement.expect = fields.get("expect", "") or ""
        requirement.priority = fields.get("priority", "中")
        requirement.category = fields.get("category", "通用") or "通用"
        requirement.deadline = fields.get("deadline") or None
        _validate_deadline(requirement.deadline)
        # 重提时可改项目归属（校验存在且启用）
        pid = fields.get("project_id") or None
        if pid:
            project = db.session.get(Project, int(pid))
            require(project and project.is_active, "所选项目不存在或已停用", 400)
            requirement.project_id = project.id
        else:
            requirement.project_id = None
        requirement.status = "pending"
        requirement.reject_reason = None
        audit(actor, "重新提报需求", f"#{requirement.id}")
        db.session.commit()
        return "已重新提报，等待审核"
    except RequirementError:
        db.session.rollback()
        raise
    except Exception:
        db.session.rollback()
        raise RequirementError("操作失败", 500)


# --------------------------------------------------------------------------- #
# 经理审批（核心动作，做成一等公民）
# --------------------------------------------------------------------------- #
def review(requirement, actor, decision, reason=None):
    decision = (decision or "").lower()
    require(can_review_requirement(actor, requirement),
            "你无权审核该需求（仅负责该项目的经理或高级经理/管理员可审核）", 403)
    require(requirement.status == "pending", "当前需求不在待审核状态，无法审核", 400)
    require(requirement.withdrawn != 1, "该需求已被提交人撤回", 400)
    require(decision in ("approve", "reject"), "未知的审核动作", 400)
    try:
        requirement.reviewed_by = actor.id
        requirement.reviewed_at = now_str()
        if decision == "approve":
            requirement.status = "approved"
            requirement.reject_reason = None
            audit(actor, "审核通过需求", f"#{requirement.id}")
            ns.notify(requirement.submitter_id,
                      f"你的需求《{requirement.title}》已通过审核",
                      link=f"/req/{requirement.id}", action="审核通过")
            msg = "已通过，需求进入需求池"
        else:
            reason = (reason or "").strip()
            require(reason, "驳回必须填写原因", 400)
            requirement.status = "rejected"
            requirement.reject_reason = reason
            audit(actor, "驳回需求", f"#{requirement.id} 原因:{reason}")
            ns.notify(requirement.submitter_id,
                      f"你的需求《{requirement.title}》被驳回：{reason}",
                      link=f"/req/{requirement.id}", action="驳回需求")
            msg = "已驳回"
        db.session.commit()
        return msg
    except RequirementError:
        db.session.rollback()
        raise
    except Exception:
        db.session.rollback()
        raise RequirementError("审核操作失败，请重试", 500)


# --------------------------------------------------------------------------- #
# 认领 / 协同
# --------------------------------------------------------------------------- #
def claim(requirement, actor):
    require(requirement.status in ("approved", "in_progress"), "该需求当前不可认领", 400)
    existing = Claim.query.filter_by(req_id=requirement.id, user_id=actor.id).first()
    require(not existing, "你已认领过该需求", 400)
    try:
        leader = Claim.query.filter_by(req_id=requirement.id, is_leader=1).first()
        if leader is None:
            db.session.add(Claim(
                req_id=requirement.id, user_id=actor.id, is_leader=1,
                status="confirmed", claimed_at=now_str(),
                confirmed_at=now_str(), confirmed_by=actor.id,
            ))
            if requirement.status != "in_progress":
                requirement.status = "in_progress"
            audit(actor, "主认领需求", f"#{requirement.id}")
            ns.notify(requirement.submitter_id,
                      f"你的需求《{requirement.title}》已由 {actor.display_name} 认领并开始处理",
                      link=f"/req/{requirement.id}", action="主认领")
            msg = "认领成功，你是该需求的主认领人；其他成员加入协同需你确认"
        else:
            db.session.add(Claim(
                req_id=requirement.id, user_id=actor.id, is_leader=0,
                status="pending", claimed_at=now_str(),
            ))
            audit(actor, "申请协同认领", f"#{requirement.id}")
            ns.notify(leader.user_id,
                      f"{actor.display_name} 申请协同认领需求《{requirement.title}》",
                      link=f"/req/{requirement.id}", action="协同申请")
            msg = "协同认领申请已提交，等待主认领人确认"
        db.session.commit()
        return msg
    except RequirementError:
        db.session.rollback()
        raise
    except Exception:
        db.session.rollback()
        raise RequirementError("认领操作失败", 500)


def decide_claim(claim, actor, decision):
    require(decision in ("confirm", "reject"), "未知操作", 400)
    leader = Claim.query.filter_by(req_id=claim.req_id, is_leader=1).first()
    is_leader_self = leader and leader.user_id == actor.id
    require(is_leader_self or actor.role in ROLE_MANAGER,
            "只有主认领人或项目经理/管理员可以处理协同申请", 403)
    # 主认领记录由认领动作自动确认，不允许经协同确认流程被改（避免主认领被置为 rejected 卡死需求）
    require(not claim.is_leader or actor.role in ROLE_MANAGER,
            "主认领记录不可经协同确认流程修改", 403)
    try:
        claim.confirmed_at = now_str()
        claim.confirmed_by = actor.id
        if decision == "confirm":
            claim.status = "confirmed"
            audit(actor, "确认协同认领", f"claim#{claim.id} req#{claim.req_id}")
            ns.notify(claim.user_id,
                      f"你的协同认领申请（需求#{claim.req_id}）已通过",
                      link=f"/req/{claim.req_id}", action="协同确认")
            msg = "已确认协同成员加入"
        else:
            claim.status = "rejected"
            audit(actor, "拒绝协同认领", f"claim#{claim.id} req#{claim.req_id}")
            ns.notify(claim.user_id,
                      f"你的协同认领申请（需求#{claim.req_id}）被拒绝",
                      link=f"/req/{claim.req_id}", action="协同拒绝")
            msg = "已拒绝该协同申请"
        db.session.commit()
        return msg
    except Exception:
        db.session.rollback()
        raise RequirementError("操作失败", 500)


# --------------------------------------------------------------------------- #
# 子任务分工 / 进度
# --------------------------------------------------------------------------- #
def _is_leader(requirement, actor):
    leader = Claim.query.filter_by(req_id=requirement.id, is_leader=1).first()
    return bool(leader and leader.user_id == actor.id)


def add_subtask(requirement, actor, title, assignee_id=None,
                role_tag="", deliverable="", deadline=None):
    title = (title or "").strip()
    require(title, "子任务标题不能为空", 400)
    require(_is_leader(requirement, actor) or actor.role in ROLE_MANAGER,
            "只有主认领人或项目经理/管理员可以拆分任务", 403)
    try:
        db.session.add(Subtask(
            req_id=requirement.id, title=title,
            assignee_id=assignee_id, role_tag=role_tag or "",
            deliverable=deliverable or "", deadline=deadline or None,
            status="todo", progress=0, created_at=now_str(),
        ))
        audit(actor, "新增子任务", f"req#{requirement.id} {title}")
        db.session.commit()
        return "子任务已创建"
    except Exception:
        db.session.rollback()
        raise RequirementError("创建子任务失败", 500)


def update_subtask(subtask, actor, status, progress):
    require(status in ("todo", "doing", "done"), "非法的任务状态", 400)
    allowed = (subtask.assignee_id == actor.id
               or _is_leader(subtask.requirement, actor)
               or actor.role in ROLE_MANAGER)
    require(allowed, "只有负责人、主认领人或经理/管理员可以更新进度", 403)
    try:
        progress = max(0, min(100, int(progress or 0)))
        if status == "done":
            progress = 100
        subtask.status = status
        subtask.progress = progress
        subtask.done_at = now_str() if status == "done" else None
        audit(actor, "更新子任务进度", f"subtask#{subtask.id} {status} {progress}%")
        if status == "done":
            leader = Claim.query.filter_by(req_id=subtask.req_id, is_leader=1).first()
            if leader and leader.user_id != actor.id:
                ns.notify(leader.user_id,
                          f"子任务《{subtask.title}》已完成（需求#{subtask.req_id}）",
                          link=f"/req/{subtask.req_id}", action="子任务完成")
        db.session.commit()
        return "进度已更新"
    except RequirementError:
        db.session.rollback()
        raise
    except Exception:
        db.session.rollback()
        raise RequirementError("更新失败", 500)


# --------------------------------------------------------------------------- #
# 标记完成（可靠校验：进行中 + 无未完成子任务）
# --------------------------------------------------------------------------- #
def finish(requirement, actor):
    require(_is_leader(requirement, actor) or actor.role in ROLE_MANAGER,
            "只有主认领人或项目经理/管理员可以标记完成", 403)
    require(requirement.status == "in_progress", "只有进行中的需求可以标记完成", 400)
    open_count = Subtask.query.filter_by(req_id=requirement.id).filter(
        Subtask.status != "done"
    ).count()
    require(open_count == 0, f"还有 {open_count} 个子任务未完成，无法标记需求完成", 400)
    try:
        requirement.status = "done"
        requirement.completed_at = now_str()
        audit(actor, "需求标记完成", f"#{requirement.id}")
        ns.notify(requirement.submitter_id,
                  f"你的需求《{requirement.title}》已标记完成",
                  link=f"/req/{requirement.id}", action="需求完成")
        # 仅通知该需求相关的审批人（项目负责经理 + 审核所有项目的经理 + 管理员），
        # 不再广播给“仅审核指派项目”且看不到该需求的经理，避免信息越权。
        ns.notify_project_approvers(requirement,
                           f"需求《{requirement.title}》已由 {actor.display_name} 标记完成",
                           link=f"/req/{requirement.id}", action="需求完成", exclude_user_id=actor.id)
        db.session.commit()
        return "需求已标记完成"
    except Exception:
        db.session.rollback()
        raise RequirementError("操作失败", 500)


# --------------------------------------------------------------------------- #
# 撤回（提交人撤销待审） / 软删（留痕不物理删）
# --------------------------------------------------------------------------- #
def withdraw(requirement, actor):
    """提交人撤回待审的需求。撤回后从所有常规列表消失，可重新提交。"""
    require(requirement.status == "pending", "只有待审核的需求可以撤回", 400)
    require(requirement.submitter_id == actor.id, "只有提交人可以撤回需求", 403)
    try:
        requirement.withdrawn = 1
        audit(actor, "撤回需求", f"#{requirement.id}")
        db.session.commit()
        return "需求已撤回"
    except Exception:
        db.session.rollback()
        raise RequirementError("操作失败", 500)


def unwithdraw(requirement, actor):
    """提交人重新提交已撤回的需求。"""
    require(requirement.withdrawn == 1, "该需求未处于撤回状态", 400)
    require(requirement.submitter_id == actor.id, "只有提交人可以重新提交", 403)
    try:
        requirement.withdrawn = 0
        audit(actor, "重新提交需求", f"#{requirement.id}")
        db.session.commit()
        return "需求已重新提交，等待审核"
    except Exception:
        db.session.rollback()
        raise RequirementError("操作失败", 500)


def soft_delete(requirement, actor):
    """软删：提交人（待审/驳回状态）或经理/管理员可删；物理保留，留审计。"""
    owner = requirement.submitter_id == actor.id
    is_admin = actor.role in ROLE_MANAGER
    require(owner or is_admin, "只有提交人或经理/管理员可以删除需求", 403)
    # 管理员可删任意状态；提交人仅能删待审/驳回状态（进行中/已完成的需联系经理）
    if owner and not is_admin:
        require(requirement.status in ("pending", "rejected"),
                "已审核/进行中的需求请联系经理删除", 400)
    try:
        requirement.is_deleted = 1
        requirement.deleted_at = now_str()
        audit(actor, "删除需求（软删）", f"#{requirement.id}")
        db.session.commit()
        return "需求已删除"
    except Exception:
        db.session.rollback()
        raise RequirementError("操作失败", 500)


def restore(requirement, actor):
    """管理员从回收站恢复。"""
    require(actor.role in ROLE_MANAGER, "只有经理/管理员可以恢复需求", 403)
    try:
        requirement.is_deleted = 0
        requirement.deleted_at = None
        audit(actor, "恢复需求", f"#{requirement.id}")
        db.session.commit()
        return "需求已恢复"
    except Exception:
        db.session.rollback()
        raise RequirementError("操作失败", 500)
