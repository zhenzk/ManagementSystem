# -*- coding: utf-8 -*-
"""需求附件：文件存本地 uploads/（static 之外，强制经认证路由下载），库仅存元数据。"""
import os
import shutil
import uuid

from app.config import PROJECT_DIR
from app.extensions import db
from app.models import Attachment
from app.utils import now_str, audit

# 存放于 static 之外：/static/uploads 可被免鉴权直出，uploads/ 只能经
# /attachment/<id>/download（登录 + 需求可见性校验）访问。
UPLOAD_DIR = os.path.join(PROJECT_DIR, "uploads")
DELETED_UPLOAD_DIR = os.path.join(UPLOAD_DIR, ".deleted")
# 旧版遗留目录（v1 曾存于 static/uploads），启动时自动迁移
_LEGACY_UPLOAD_DIR = os.path.join(PROJECT_DIR, "static", "uploads")
ALLOWED_EXT = {
    ".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp",
    ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx",
    ".txt", ".csv", ".zip", ".rar", ".7z", ".dwg",
}
MAX_SIZE = 20 * 1024 * 1024  # 20MB


def _human_size(n):
    if n < 1024:
        return f"{n}B"
    if n < 1024 * 1024:
        return f"{n / 1024:.0f}KB"
    return f"{n / 1024 / 1024:.1f}MB"


def _remove_upload_file(path):
    """移除附件物理文件。

    WorkBuddy 的 Windows 沙箱会拦截 os.remove 并要求进回收站；附件删除是业务内
    部文件清理，不应因此阻断数据库记录删除。这里先将文件移出可下载目录，若同名
    已存在则补随机后缀，保证下载路由立刻失效，并避免直接删除触发沙箱限制。
    """
    if not os.path.exists(path):
        return
    os.makedirs(DELETED_UPLOAD_DIR, exist_ok=True)
    base = os.path.basename(path)
    dst = os.path.join(DELETED_UPLOAD_DIR, base)
    if os.path.exists(dst):
        stem, ext = os.path.splitext(base)
        dst = os.path.join(DELETED_UPLOAD_DIR, f"{stem}_{uuid.uuid4().hex}{ext}")
    shutil.move(path, dst)
def save_attachment(requirement, actor, file):
    if not file or not getattr(file, "filename", ""):
        raise ValueError("未选择文件")
    ext = os.path.splitext(file.filename)[1].lower()
    if ext not in ALLOWED_EXT:
        raise ValueError("不支持的文件类型（允许图片/文档/压缩包等）")
    file.seek(0, os.SEEK_END)
    size = file.tell()
    file.seek(0)
    if size == 0:
        raise ValueError("文件为空")
    if size > MAX_SIZE:
        raise ValueError("文件超过 20MB 上限")
    os.makedirs(UPLOAD_DIR, exist_ok=True)
    saved = f"{requirement.id}_{uuid.uuid4().hex}{ext}"
    path = os.path.join(UPLOAD_DIR, saved)
    file.save(path)
    att = Attachment(
        req_id=requirement.id, user_id=actor.id,
        filename=file.filename, saved_name=saved, size=size,
        created_at=now_str(),
    )
    db.session.add(att)
    audit(actor, "上传附件", f"#{requirement.id} {file.filename}")
    db.session.commit()
    return att


def delete_attachment(aid, actor):
    att = db.session.get(Attachment, aid)
    if not att:
        raise ValueError("附件不存在")
    if att.user_id != actor.id and actor.role not in ("manager", "admin"):
        raise ValueError("只能删除自己上传的附件")
    path = os.path.join(UPLOAD_DIR, att.saved_name)
    _remove_upload_file(path)
    db.session.delete(att)
    db.session.commit()
    return True


def human_size(n):
    return _human_size(n)


def migrate_legacy_uploads(logger=None):
    """把旧版 static/uploads 中的附件迁移到 uploads/（可重复调用，幂等）。

    迁移完成后清空旧目录，避免遗留文件继续被 /static/uploads 免鉴权直出。
    """
    if not os.path.isdir(_LEGACY_UPLOAD_DIR):
        return 0
    os.makedirs(UPLOAD_DIR, exist_ok=True)
    moved = 0
    for name in os.listdir(_LEGACY_UPLOAD_DIR):
        src = os.path.join(_LEGACY_UPLOAD_DIR, name)
        dst = os.path.join(UPLOAD_DIR, name)
        if not os.path.isfile(src):
            continue
        if not os.path.exists(dst):
            shutil.move(src, dst)
        else:
            os.remove(src)  # 目标已存在，删除旧副本
        moved += 1
    try:
        os.rmdir(_LEGACY_UPLOAD_DIR)
    except OSError:
        pass  # 目录非空（含子目录等），保留但不影响安全：新文件不再写入此处
    if moved and logger:
        logger.info("已将 %d 个旧附件从 static/uploads 迁移到 uploads/", moved)
    return moved
