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
from app.models import Requirement, Claim, Subtask, Project, User
from app.services.visibility import assigned_project_ids
from app.utils import now_str, audit
from app.services import notification_service as ns
from app.services import settings_service as ss
from app.services import webhook_service as wh


# 角色常量
ROLE_MANAGER = ("manager", "admin")

# 输入约束
TITLE_MAX = 200
_DEADLINE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

# 需求状态集合
REQ_STATES = {"pending", "approved", "planned", "rejected", "in_progress", "testing", "done", "closed"}

# 需求状态机：当前状态 -> 允许触发的动作集合
#   pending(待经理审核) --approve--> approved(已通过·入池)
#                       --reject--> rejected(已驳回)
#   approved(已通过)     --start---> in_progress(首个主认领触发 / 经理指派触发)
#   rejected(已驳回)     --resubmit-> pending(提交人修改后重提)
#   in_progress(进行中)  --finish--> done(完成)
#   done                 (终态)
REQ_TRANSITIONS = {
    "pending": {"approve", "reject"},
    "approved": {"plan", "start", "assign"},
    "planned": {"start", "assign"},
    "rejected": {"resubmit"},
    "in_progress": {"submit_test", "assign"},
    "testing": {"reopen", "close", "accept"},
    "done": set(),
    "closed": set(),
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
            # 非数字 project_id（如被改过的旧表单）按项目不存在处理，
            # 给明确 400，不让 int() 落进笼统 500。
            project = db.session.get(Project, int(pid)) if str(pid).isdigit() else None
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
        db.session.flush()  # 取 id 生成业务编号
        r.req_no = f"REQ-{(r.created_at or now_str())[:7].replace('-', '')}-{r.id:04d}"
        audit(actor, "提交需求", f"{r.req_no} {title}")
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
        wh.deliver(f"【新需求待审】{r.req_no} {title}",
                   f"提交人：{actor.display_name}\n优先级：{r.priority}"
                   + (f"\n截止：{r.deadline}" if r.deadline else ""))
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
            project = db.session.get(Project, int(pid)) if str(pid).isdigit() else None
            require(project and project.is_active, "所选项目不存在或已停用", 400)
            requirement.project_id = project.id
        else:
            requirement.project_id = None
        requirement.status = "pending"
        requirement.reject_reason = None
        audit(actor, "重新提报需求", f"#{requirement.id}")
        ns.notify_project_approvers(
            requirement,
            f"{actor.display_name} 重新提报了需求《{requirement.title}》，待你复审",
            link=f"/req/{requirement.id}", action="重新提报")
        wh.deliver(f"【重新提报】{requirement.req_no} {requirement.title}",
                   f"提交人：{actor.display_name}，驳回后修改重提，等待复审")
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
            wh.deliver(f"【需求通过】{requirement.req_no} {requirement.title}",
                       f"审核人：{actor.display_name}，已进入需求池等待认领/指派")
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
            wh.deliver(f"【需求驳回】{requirement.req_no} {requirement.title}",
                       f"审核人：{actor.display_name}\n原因：{reason}")
            msg = "已驳回"
        db.session.commit()
        return msg
    except RequirementError:
        db.session.rollback()
        raise
    except Exception:
        db.session.rollback()
        raise RequirementError("审核操作失败，请重试", 500)


def plan(requirement, actor):
    require(actor.role in ROLE_MANAGER, "只有项目经理/管理员可以将需求排期", 403)
    require(requirement.status in ("approved",), "只有已通过的需求可以排期", 400)
    try:
        requirement.status = "planned"
        audit(actor, "需求排期", f"#{requirement.id}")
        ns.notify(requirement.submitter_id,
                  f"你的需求《{requirement.title}》已进入排期阶段",
                  link=f"/req/{requirement.id}", action="需求排期")
        wh.deliver(f"【需求排期】{requirement.req_no} {requirement.title}",
                   f"操作人：{actor.display_name}")
        db.session.commit()
        return "需求已标记为已排期"
    except Exception:
        db.session.rollback()
        raise RequirementError("操作失败", 500)


# --------------------------------------------------------------------------- #
# 经理指派 / 主认领转移 / 排期（调度三件套：派活、换人、定期）
# --------------------------------------------------------------------------- #
def assign(requirement, actor, assignee_id, note=""):
    """经理把需求指派给具体责任人。

    - 与认领互补：指派记录在 requirements.assignee_*，供报表与看板展示责任归属；
    - 指派时若尚无主认领人，自动为被指派人建立主认领记录并把状态推进到 in_progress
      （保证 finish/验收等依赖主认领的流程可正常运转）；
    - 已有主认领人时仅更新指派字段，不改动认领关系（换主认领请用 transfer_leader）。
    """
    require(actor.role in ROLE_MANAGER, "只有项目经理/管理员可以指派需求", 403)
    require(requirement.status in ("approved", "planned", "in_progress"),
            "当前状态不可指派（需已通过审核）", 400)
    try:
        # 非数字 assignee_id 按不存在处理，给明确 400，不落笼统 500。
        assignee = (db.session.get(User, int(assignee_id))
                    if str(assignee_id).isdigit() else None)
        require(assignee is not None and assignee.active, "被指派人不存在或已停用", 400)
        requirement.assignee_id = assignee.id
        requirement.assigned_by = actor.id
        requirement.assigned_at = now_str()
        leader = Claim.query.filter_by(req_id=requirement.id, is_leader=1).first()
        created_leader = False
        if leader is None:
            db.session.add(Claim(
                req_id=requirement.id, user_id=assignee.id, is_leader=1,
                status="confirmed", claimed_at=now_str(),
                confirmed_at=now_str(), confirmed_by=actor.id,
            ))
            created_leader = True
        if requirement.status != "in_progress":
            requirement.status = "in_progress"
        note = (note or "").strip()
        audit(actor, "指派需求", f"#{requirement.id} -> {assignee.display_name}"
              + (f" 备注:{note}" if note else ""))
        ns.notify(assignee.id,
                  f"{actor.display_name} 将需求《{requirement.title}》指派给你"
                  + (f"：{note}" if note else ""),
                  link=f"/req/{requirement.id}", action="需求指派")
        if requirement.submitter_id != assignee.id:
            ns.notify(requirement.submitter_id,
                      f"你的需求《{requirement.title}》已由经理指派给 {assignee.display_name}",
                      link=f"/req/{requirement.id}", action="需求指派")
        wh.deliver(f"【需求指派】{requirement.req_no} {requirement.title}",
                   f"指派人：{actor.display_name} → 责任人：{assignee.display_name}"
                   + (f"\n备注：{note}" if note else ""))
        db.session.commit()
        msg = "已指派给 " + assignee.display_name
        if created_leader:
            msg += "，并自动登记为主认领人"
        return msg
    except RequirementError:
        db.session.rollback()
        raise
    except Exception:
        db.session.rollback()
        raise RequirementError("指派失败，请重试", 500)


def transfer_leader(requirement, actor, new_leader_id, note=""):
    """经理把主认领人转移给他人（原主认领人离职/请假/调岗时救火）。

    - 原主认领记录降级为普通协同（is_leader=0，保留留痕）；
    - 新主认领人若无认领记录则自动建立 confirmed 记录；
    - 同步刷新指派责任人字段，保证责任归属一致。
    """
    require(actor.role in ROLE_MANAGER, "只有项目经理/管理员可以转移主认领人", 403)
    require(requirement.status in ("approved", "planned", "in_progress", "testing"),
            "当前状态不可转移主认领", 400)
    try:
        # 非数字 new_leader_id 按不存在处理，给明确 400，不落笼统 500。
        new_leader = (db.session.get(User, int(new_leader_id))
                      if str(new_leader_id).isdigit() else None)
        require(new_leader is not None and new_leader.active, "新主认领人不存在或已停用", 400)
        old_leader = Claim.query.filter_by(req_id=requirement.id, is_leader=1).first()
        require(old_leader is None or old_leader.user_id != new_leader.id,
                "该成员已是主认领人", 400)
        if old_leader is not None:
            old_leader.is_leader = 0
        existing = Claim.query.filter_by(req_id=requirement.id, user_id=new_leader.id).first()
        if existing is not None:
            existing.is_leader = 1
            existing.status = "confirmed"
            existing.confirmed_at = now_str()
            existing.confirmed_by = actor.id
        else:
            db.session.add(Claim(
                req_id=requirement.id, user_id=new_leader.id, is_leader=1,
                status="confirmed", claimed_at=now_str(),
                confirmed_at=now_str(), confirmed_by=actor.id,
            ))
        requirement.assignee_id = new_leader.id
        requirement.assigned_by = actor.id
        requirement.assigned_at = now_str()
        note = (note or "").strip()
        old_name = old_leader.user.display_name if old_leader else "（无）"
        audit(actor, "转移主认领", f"#{requirement.id} {old_name} -> {new_leader.display_name}"
              + (f" 原因:{note}" if note else ""))
        for uid in {old_leader.user_id if old_leader else None, requirement.submitter_id} - {None, new_leader.id}:
            ns.notify(uid,
                      f"需求《{requirement.title}》主认领人已由 {old_name} 转移为 {new_leader.display_name}"
                      + (f"：{note}" if note else ""),
                      link=f"/req/{requirement.id}", action="认领转移")
        ns.notify(new_leader.id,
                  f"{actor.display_name} 将需求《{requirement.title}》的主认领转移给你，请尽快接手"
                  + (f"：{note}" if note else ""),
                  link=f"/req/{requirement.id}", action="认领转移")
        wh.deliver(f"【认领转移】{requirement.req_no} {requirement.title}",
                   f"操作人：{actor.display_name}\n主认领：{old_name} → {new_leader.display_name}")
        db.session.commit()
        return f"主认领人已转移给 {new_leader.display_name}"
    except RequirementError:
        db.session.rollback()
        raise
    except Exception:
        db.session.rollback()
        raise RequirementError("转移失败，请重试", 500)


def update_schedule(requirement, actor, planned_start=None, planned_end=None, note=""):
    """经理设置/调整需求计划起止日期（排期）。"""
    require(actor.role in ROLE_MANAGER, "只有项目经理/管理员可以设置排期", 403)
    require(requirement.status not in ("closed",), "已关闭的需求不可再排期", 400)
    for d in (planned_start, planned_end):
        if d:
            _validate_deadline(d)
    if planned_start and planned_end:
        require(planned_start <= planned_end, "计划开始日期不能晚于计划完成日期", 400)
    try:
        old = f"{requirement.planned_start or '—'} ~ {requirement.planned_end or '—'}"
        requirement.planned_start = planned_start or None
        requirement.planned_end = planned_end or None
        new = f"{requirement.planned_start or '—'} ~ {requirement.planned_end or '—'}"
        note = (note or "").strip()
        audit(actor, "调整排期", f"#{requirement.id} {old} -> {new}"
              + (f" 说明:{note}" if note else ""))
        recipients = ({requirement.submitter_id}
                      | {c.user_id for c in
                         Claim.query.filter_by(req_id=requirement.id).all()}) - {actor.id}
        for uid in recipients:
            ns.notify(uid,
                      f"需求《{requirement.title}》排期已调整为 {new}",
                      link=f"/req/{requirement.id}", action="排期调整")
        db.session.commit()
        return f"排期已更新：{new}"
    except RequirementError:
        db.session.rollback()
        raise
    except Exception:
        db.session.rollback()
        raise RequirementError("排期更新失败，请重试", 500)
    except Exception:
        db.session.rollback()
        raise RequirementError("操作失败", 500)


# --------------------------------------------------------------------------- #
# 认领 / 协同
# --------------------------------------------------------------------------- #
def claim(requirement, actor):
    require(requirement.status in ("approved", "planned", "in_progress"), "该需求当前不可认领", 400)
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
            wh.deliver(f"【需求认领】{requirement.req_no} {requirement.title}",
                       f"主认领人：{actor.display_name}，需求进入进行中")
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
            wh.deliver(f"【协同申请】{requirement.req_no} {requirement.title}",
                       f"申请人：{actor.display_name}，等待主认领人确认")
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
    require(not claim.is_leader,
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
            wh.deliver(f"【协同确认】{claim.requirement.req_no or ('#' + str(claim.req_id))} {claim.requirement.title}",
                       f"{claim.user.display_name} 加入协同（确认人：{actor.display_name}）")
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


def _parse_hours(value, label):
    """工时字段解析：非数字给明确 400，不落笼统 500；负数夹紧到 0。"""
    try:
        return max(0.0, float(value or 0))
    except (TypeError, ValueError):
        raise RequirementError(f"{label}必须是数字", 400)


def _parse_progress(value):
    try:
        return max(0, min(100, int(value or 0)))
    except (TypeError, ValueError):
        raise RequirementError("进度必须是 0-100 的整数", 400)


def add_subtask(requirement, actor, title, assignee_id=None,
                role_tag="", deliverable="", deadline=None, reviewer_id=None,
                priority="中", estimate_hours=0):
    title = (title or "").strip()
    require(title, "子任务标题不能为空", 400)
    require(_is_leader(requirement, actor) or actor.role in ROLE_MANAGER,
            "只有主认领人或项目经理/管理员可以拆分任务", 403)
    estimate = _parse_hours(estimate_hours, "预估工时")
    try:
        db.session.add(Subtask(
            req_id=requirement.id, title=title,
            assignee_id=assignee_id, reviewer_id=reviewer_id or None,
            role_tag=role_tag or "", deliverable=deliverable or "",
            priority=priority or "中", estimate_hours=estimate, actual_hours=0,
            blocked_reason="", deadline=deadline or None,
            status="todo", progress=0, created_at=now_str(),
        ))
        audit(actor, "新增子任务", f"req#{requirement.id} {title}")
        db.session.commit()
        return "子任务已创建"
    except Exception:
        db.session.rollback()
        raise RequirementError("创建子任务失败", 500)


def update_subtask(subtask, actor, status, progress, reviewer_id=None,
                   blocked_reason="", estimate_hours=0, actual_hours=0, priority="中"):
    require(status in ("todo", "doing", "blocked", "testing", "done"), "非法的任务状态", 400)
    allowed = (subtask.assignee_id == actor.id
               or _is_leader(subtask.requirement, actor)
               or actor.role in ROLE_MANAGER)
    require(allowed, "只有负责人、主认领人或经理/管理员可以更新进度", 403)
    try:
        progress = _parse_progress(progress)
        if status == "done":
            progress = 100
        if status == "blocked":
            require((blocked_reason or "").strip(), "阻塞状态必须填写阻塞原因", 400)
        if status == "testing":
            require(str(reviewer_id).isdigit(), "测试中状态需要指定验收人", 400)
        subtask.status = status
        subtask.progress = progress
        subtask.reviewer_id = int(reviewer_id) if str(reviewer_id).isdigit() else None
        subtask.blocked_reason = (blocked_reason or "").strip()
        subtask.estimate_hours = _parse_hours(estimate_hours, "预估工时")
        subtask.actual_hours = _parse_hours(actual_hours, "实际工时")
        subtask.priority = priority or "中"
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


def _is_acceptance_authorized(requirement, actor, for_close=False):
    """验收/打回/关闭权限：提交人或经理/管理员。

    主认领人负责交付，不默认具备自验收权限；避免“自己提交、自己验收”导致闭环失真。
    进一步收紧：提交人同时是主认领人（自提自领）时，不得自行验收/打回，须经理把关；
    仅「关闭已验收通过(done)的需求」视为归档动作，提交人仍可执行。
    """
    if actor.role in ROLE_MANAGER:
        return True
    if requirement.submitter_id != actor.id:
        return False
    if for_close and requirement.status == "done":
        return True
    leader = Claim.query.filter_by(req_id=requirement.id, is_leader=1).first()
    return not (leader and leader.user_id == actor.id)


def can_accept_requirement(requirement, actor):
    """视图层用：testing 状态下能否显示「验收通过/打回执行」。"""
    if requirement.status != "testing":
        return False
    return _is_acceptance_authorized(requirement, actor)


def can_close_requirement(requirement, actor):
    """视图层用：能否显示「关闭需求」。"""
    if requirement.status not in ("testing", "done"):
        return False
    return _is_acceptance_authorized(requirement, actor, for_close=True)


# --------------------------------------------------------------------------- #
# 提交测试 / 关闭（可靠校验：进行中 + 无未完成子任务）
# --------------------------------------------------------------------------- #
def finish(requirement, actor):
    require(_is_leader(requirement, actor) or actor.role in ROLE_MANAGER,
            "只有主认领人或项目经理/管理员可以提交测试", 403)
    require(requirement.status == "in_progress", "只有进行中的需求可以提交测试", 400)
    open_count = Subtask.query.filter_by(req_id=requirement.id).filter(
        Subtask.status != "done"
    ).count()
    require(open_count == 0, f"还有 {open_count} 个子任务未完成，无法进入测试/验收", 400)
    try:
        requirement.status = "testing"
        requirement.testing_at = now_str()
        audit(actor, "需求提交测试", f"#{requirement.id}")
        ns.notify(requirement.submitter_id,
                  f"你的需求《{requirement.title}》已进入测试/验收阶段",
                  link=f"/req/{requirement.id}", action="需求测试")
        ns.notify_project_approvers(requirement,
                           f"需求《{requirement.title}》已由 {actor.display_name} 提交测试/验收",
                           link=f"/req/{requirement.id}", action="需求测试", exclude_user_id=actor.id)
        wh.deliver(f"【提测验收】{requirement.req_no} {requirement.title}",
                   f"提交人：{actor.display_name}，等待提交人/经理验收")
        db.session.commit()
        return "需求已进入测试/验收阶段"
    except Exception:
        db.session.rollback()
        raise RequirementError("操作失败", 500)


def accept(requirement, actor, note=""):
    require(_is_acceptance_authorized(requirement, actor),
            "只有提交人或项目经理/管理员可以确认验收通过", 403)
    require(requirement.status == "testing", "只有测试/验收中的需求可以确认通过", 400)
    try:
        requirement.accepted_by = actor.id
        requirement.accepted_at = now_str()
        requirement.acceptance_note = (note or "").strip() or "验收通过"
        requirement.status = "done"
        requirement.completed_at = requirement.completed_at or now_str()
        audit(actor, "需求验收通过", f"#{requirement.id}")
        ns.notify(requirement.submitter_id,
                  f"你的需求《{requirement.title}》已验收通过",
                  link=f"/req/{requirement.id}", action="需求验收")
        wh.deliver(f"【验收通过】{requirement.req_no} {requirement.title}",
                   f"验收人：{actor.display_name}")
        db.session.commit()
        return "需求已验收通过"
    except Exception:
        db.session.rollback()
        raise RequirementError("操作失败", 500)


def reopen(requirement, actor, note=""):
    require(_is_acceptance_authorized(requirement, actor),
            "只有提交人或项目经理/管理员可以打回执行", 403)
    require(requirement.status == "testing", "只有测试/验收中的需求可以打回执行", 400)
    note = (note or "").strip()
    require(note, "打回执行必须填写原因", 400)
    try:
        requirement.acceptance_note = note
        requirement.status = "in_progress"
        audit(actor, "需求验收打回", f"#{requirement.id} {note}")
        ns.notify(requirement.submitter_id,
                  f"你的需求《{requirement.title}》验收未通过：{note}",
                  link=f"/req/{requirement.id}", action="需求打回")
        wh.deliver(f"【验收打回】{requirement.req_no} {requirement.title}",
                   f"操作人：{actor.display_name}\n原因：{note}")
        db.session.commit()
        return "需求已打回执行"
    except RequirementError:
        db.session.rollback()
        raise
    except Exception:
        db.session.rollback()
        raise RequirementError("操作失败", 500)


def close(requirement, actor, close_note="", retrospective=""):
    require(_is_acceptance_authorized(requirement, actor, for_close=True),
            "只有提交人或项目经理/管理员可以关闭需求", 403)
    require(requirement.status in ("testing", "done"), "只有测试/验收中或已验收通过的需求可以关闭", 400)
    try:
        if requirement.status == "testing":
            requirement.accepted_by = actor.id
            requirement.accepted_at = now_str()
            requirement.acceptance_note = requirement.acceptance_note or "关闭时默认视为验收通过"
            requirement.completed_at = requirement.completed_at or now_str()
        requirement.status = "closed"
        requirement.closed_at = now_str()
        requirement.close_note = (close_note or "").strip()
        requirement.retrospective = (retrospective or "").strip()
        audit(actor, "需求关闭", f"#{requirement.id}")
        ns.notify(requirement.submitter_id,
                  f"你的需求《{requirement.title}》已关闭",
                  link=f"/req/{requirement.id}", action="需求关闭")
        wh.deliver(f"【需求关闭】{requirement.req_no} {requirement.title}",
                   f"操作人：{actor.display_name}")
        db.session.commit()
        return "需求已关闭"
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
        ns.notify_project_approvers(
            requirement,
            f"{actor.display_name} 重新提交了撤回的需求《{requirement.title}》，待你审核",
            link=f"/req/{requirement.id}", action="重新提交")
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
