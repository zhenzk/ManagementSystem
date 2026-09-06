# -*- coding: utf-8 -*-
"""通用工具：时间、客户端 IP、操作审计、密保答案哈希、权限装饰器、图表。"""
import hashlib
import math
from datetime import datetime
from markupsafe import escape


def now_str():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def hash_security_answer(answer):
    """密保答案统一小写后 SHA-256 存储（不存明文）。"""
    return hashlib.sha256((answer or "").strip().lower().encode("utf-8")).hexdigest()


def is_security_answer_hash(value):
    """判断存量密保答案是否已是 64 位十六进制哈希。"""
    v = (value or "").strip().lower()
    return len(v) == 64 and all(c in "0123456789abcdef" for c in v)


def verify_security_answer(stored, answer):
    """校验密保答案：新数据为哈希比对，旧明文数据回退比对（登录时无需迁移也可用）。"""
    if not stored:
        return False
    if is_security_answer_hash(stored):
        return stored == hash_security_answer(answer)
    return stored.strip().lower() == (answer or "").strip().lower()


def client_ip():
    """读取客户端 IP；非请求上下文（如测试）安全返回 '-'。"""
    try:
        from flask import request
        return (request.headers.get("X-Forwarded-For", request.remote_addr or "")
                .split(",")[0].strip()) or "-"
    except Exception:
        return "-"


def audit(actor, action, detail=""):
    """写入一条操作日志（随当前事务一起提交）。"""
    from app.extensions import db
    from app.models import OpLog
    db.session.add(OpLog(
        user_id=actor.id, action=action, detail=detail,
        ip=client_ip(), created_at=now_str(),
    ))


def role_required(*roles):
    """角色权限装饰器：未登录跳登录，角色不符返回 403。"""
    from functools import wraps
    from flask import redirect, url_for, abort
    from flask_login import current_user

    def deco(f):
        @wraps(f)
        def wrap(*a, **kw):
            if not current_user.is_authenticated:
                return redirect(url_for("auth.login"))
            if current_user.role not in roles:
                abort(403)
            return f(*a, **kw)
        return wrap
    return deco


# ---------------------------------------------------------------------------
# 轻量图表：服务端渲染 SVG，零外部依赖、离线可用、观感可控。
# segments / items 形如 {"value": int, "color": "#hex", "label": str}
# ---------------------------------------------------------------------------
def donut_svg(segments, size=176, thickness=22, center_value=None, center_label=None):
    """环形图。返回可直接 |safe 注入模板的 <svg> 字符串。"""
    total = sum(s.get("value", 0) for s in segments) or 1
    r = (size - thickness) / 2.0
    cx = cy = size / 2.0
    circ = 2 * math.pi * r
    arcs = []
    acc = 0.0
    for s in segments:
        v = s.get("value", 0) or 0
        if v <= 0:
            continue
        seg_len = v / total * circ
        dash = "%.2f %.2f" % (seg_len, circ - seg_len)
        arcs.append(
            '<circle cx="%.1f" cy="%.1f" r="%.1f" fill="none" stroke="%s" '
            'stroke-width="%d" stroke-dasharray="%s" stroke-dashoffset="%.2f"></circle>'
            % (cx, cy, r, s.get("color", "#cbd5e1"), thickness, dash, -acc)
        )
        acc += seg_len
    if not arcs:
        arcs.append('<circle cx="%.1f" cy="%.1f" r="%.1f" fill="none" '
                    'stroke="#e6e8ef" stroke-width="%d"></circle>'
                    % (cx, cy, r, thickness))
    inner = ""
    if center_value is not None:
        inner += ('<text x="%.1f" y="%.1f" text-anchor="middle" font-size="30" '
                  'font-weight="700" fill="#1f2430">%s</text>'
                  % (cx, cy - 2, escape(str(center_value))))
        if center_label:
            inner += ('<text x="%.1f" y="%.1f" text-anchor="middle" font-size="12" '
                      'fill="#6b7280">%s</text>'
                      % (cx, cy + 18, escape(str(center_label))))
    return ('<svg viewBox="0 0 %d %d" width="%d" height="%d" class="donut-svg" '
            'role="img" aria-label="分布环形图"><g transform="rotate(-90 %.1f %.1f)">%s</g>%s</svg>'
            % (size, size, size, size, cx, cy, "".join(arcs), inner))


def hbar_svg(items, width=300, row_h=38, bar_h=12, label_w=0):
    """横向柱状图。label 在条上方，数值在条右侧。"""
    maxv = max((i.get("value", 0) or 0) for i in items) or 1
    n = len(items)
    height = max(n * row_h, row_h)
    bar_max = width - 48
    rows = []
    y = 6
    for it in items:
        v = it.get("value", 0) or 0
        frac = v / maxv if maxv else 0
        bw = max(frac * bar_max, 2)
        rows.append(
            '<text x="0" y="%d" font-size="13" fill="#374151" font-weight="600">%s</text>'
            % (y + 12, escape(str(it.get("label", ""))))
        )
        rows.append('<rect x="0" y="%d" width="%d" height="%d" rx="6" fill="#eef0f5"></rect>'
                    % (y + 18, bar_max, bar_h))
        rows.append('<rect x="0" y="%d" width="%.1f" height="%d" rx="6" fill="%s"></rect>'
                    % (y + 18, bw, bar_h, it.get("color", "#6366f1")))
        rows.append('<text x="%d" y="%d" font-size="13" font-weight="700" fill="#374151">%s</text>'
                    % (bar_max + 8, y + 28, v))
        y += row_h
    return ('<svg viewBox="0 0 %d %d" width="100%%" height="%d" class="hbar-svg" '
            'role="img" aria-label="横向柱状图">%s</svg>'
            % (width, height, height, "".join(rows)))
