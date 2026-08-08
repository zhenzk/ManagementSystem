# -*- coding: utf-8 -*-
"""需求模板：把高频需求结构固化，现场提报时一键预填。

权限：
- 查看/预填：任意已登录用户（全员可用，降低填写成本）。
- 新建/编辑/删除：仅项目经理与管理员（模板是「标准化资产」，避免被随意改写）。
"""
from app.extensions import db
from app.models import RequisitionTemplate, User
from app.utils import now_str


class TemplateError(Exception):
    def __init__(self, message):
        super().__init__(message)
        self.message = message


def list_templates():
    """返回全部模板（按名称排序）。"""
    return RequisitionTemplate.query.order_by(RequisitionTemplate.name).all()


def get_template(tid):
    return RequisitionTemplate.query.get_or_404(tid)


def create_template(actor, fields):
    """创建模板。仅 manager/admin 应调用（由路由层把关）。"""
    name = (fields.get("name") or "").strip()
    if not name:
        raise TemplateError("模板名称不能为空")
    try:
        t = RequisitionTemplate(
            name=name,
            category=fields.get("category", "通用") or "通用",
            title=(fields.get("title") or "").strip(),
            description=(fields.get("description") or "").strip(),
            scene=(fields.get("scene") or "").strip(),
            expect=(fields.get("expect") or "").strip(),
            priority=fields.get("priority", "中") or "中",
            created_by=actor.id,
            created_at=now_str(),
        )
        db.session.add(t)
        db.session.commit()
        return t
    except TemplateError:
        db.session.rollback()
        raise
    except Exception:
        db.session.rollback()
        raise TemplateError("创建模板失败，请重试")


def update_template(tid, actor, fields):
    t = RequisitionTemplate.query.get_or_404(tid)
    name = (fields.get("name") or "").strip()
    if not name:
        raise TemplateError("模板名称不能为空")
    try:
        t.name = name
        t.category = fields.get("category", "通用") or "通用"
        t.title = (fields.get("title") or "").strip()
        t.description = (fields.get("description") or "").strip()
        t.scene = (fields.get("scene") or "").strip()
        t.expect = (fields.get("expect") or "").strip()
        t.priority = fields.get("priority", "中") or "中"
        db.session.commit()
        return t
    except TemplateError:
        db.session.rollback()
        raise
    except Exception:
        db.session.rollback()
        raise TemplateError("保存模板失败，请重试")


def delete_template(tid, actor):
    t = RequisitionTemplate.query.get_or_404(tid)
    db.session.delete(t)
    db.session.commit()
    return t


def to_form_fields(t):
    """把模板转为提报表单可用的字段字典（供 /req/new?tpl= 预填）。"""
    return {
        "title": t.title or "",
        "description": t.description or "",
        "scene": t.scene or "",
        "expect": t.expect or "",
        "priority": t.priority or "中",
        "category": t.category or "通用",
    }
