# -*- coding: utf-8 -*-
"""消息推送渠道（预留接口）：企业微信 / 钉钉 群机器人 webhook。

设计意图（用户已确认：纯内网阶段先不做 webhook，仅预留接口）：
- 默认关闭（webhook_enabled=0），本模块任何调用都不会真正发请求，安全无副作用。
- 仅当管理员在「系统设置」中开启 webhook_enabled 且填写 webhook_url 后，deliver() 才会投递。
- 纯标准库 urllib 实现，不引入第三方依赖；异常一律吞掉并返回 False，绝不阻塞主流程。

后续接入企微/钉钉时，只需在催办/通知等关键动作处调用 webhook_service.deliver(...)，无需改其它代码。
"""
import json
import urllib.request

from app.services import settings_service as ss

WEBHOOK_TYPES = ["wecom", "dingtalk"]


def is_enabled():
    """是否真正允许向 webhook 投递（配置开关 + URL 齐全）。"""
    return ss.get_bool("webhook_enabled") and bool(ss.get_str("webhook_url"))


def deliver(title, detail=""):
    """投递一条文本消息到已配置的 webhook。

    未启用 / 无 URL / 任何异常 → 返回 False（不发送、不报错）。
    启用且发送成功（HTTP 200）→ 返回 True。
    """
    url = ss.get_str("webhook_url")
    if not ss.get_bool("webhook_enabled") or not url:
        return False
    wtype = ss.get_str("webhook_type") or "wecom"
    text = title + (f"\n{detail}" if detail else "")
    try:
        # 企微与钉钉 text 类型消息体结构一致
        payload = {"msgtype": "text", "text": {"content": text}}
        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            url, data=data,
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status == 200
    except Exception:
        # 推送失败不影响业务主流程
        return False
