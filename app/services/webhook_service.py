# -*- coding: utf-8 -*-
"""消息推送渠道：企业微信 / 钉钉 群机器人 webhook。

设计约定：
- 默认关闭（webhook_enabled=0），本模块任何调用都不会真正发请求，安全无副作用。
- 仅当管理员在「系统设置」中开启 webhook_enabled 且填写 webhook_url 后，deliver() 才会投递。
- 纯标准库 urllib 实现，不引入第三方依赖；异常一律吞掉并返回 False，绝不阻塞主流程。
- 出站防护（SSRF）：仅允许 http/https；目标主机解析出的 IP 若落在
  私网/环回/链路本地/保留/组播地址段则拒绝发送。企微与钉钉机器人均为公网地址，
  正常使用不受影响；该防护阻止管理员口令泄露或配置被篡改后探测内网。

业务动作（提报/审核/认领/指派/提测/验收/催办等）只需调用 deliver(...)，无需改其它代码。
"""
import ipaddress
import json
import socket
import urllib.parse
import urllib.request

from app.services import settings_service as ss

WEBHOOK_TYPES = ["wecom", "dingtalk"]


def is_enabled():
    """是否真正允许向 webhook 投递（配置开关 + URL 齐全 + URL 安全校验通过）。"""
    url = ss.get_str("webhook_url")
    return bool(ss.get_bool("webhook_enabled") and url and _is_safe_url(url))


def deliver(title, detail=""):
    """投递一条文本消息到已配置的 webhook。

    未启用 / 无 URL / URL 未通过安全校验 / 任何异常 → 返回 False（不发送、不报错）。
    启用且发送成功（HTTP 200）→ 返回 True。
    """
    url = ss.get_str("webhook_url")
    if not ss.get_bool("webhook_enabled") or not url:
        return False
    if not _is_safe_url(url):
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


def _is_safe_url(url):
    """出站 URL 安全校验（SSRF 纵深防御）。

    1. 协议白名单：仅 http/https，拒绝 file/ftp/gopher 等；
    2. 主机边界：解析域名得到的所有 IP，任一落在私网(10/172.16/192.168)、
       环回(127/::1)、链路本地(169.254/fe80)、保留、组播、未指定段即拒绝——
       防止借服务端请求探测内网或云元数据(169.254.169.254)。
    企微(qyapi.weixin.qq.com)/钉钉(oapi.dingtalk.com)均为公网地址，正常使用不受影响。
    """
    try:
        parsed = urllib.parse.urlparse(url or "")
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            return False
        host = parsed.hostname
        if not host:
            return False
        # 字面量 IP 直接校验；域名解析后逐一校验所有地址
        try:
            addrs = [ipaddress.ip_address(host)]
        except ValueError:
            try:
                infos = socket.getaddrinfo(host, None)
            except (socket.gaierror, UnicodeError):
                return False
            addrs = []
            for info in infos:
                try:
                    addrs.append(ipaddress.ip_address(info[4][0]))
                except ValueError:
                    return False
        if not addrs:
            return False
        for ip in addrs:
            # is_global 一并覆盖 CGNAT(100.64/10)、文档/基准测试等
            # is_private 不报的非全球可达段；企微/钉钉均为全球地址。
            if (not ip.is_global or ip.is_private or ip.is_loopback
                    or ip.is_link_local or ip.is_reserved
                    or ip.is_multicast or ip.is_unspecified):
                return False
        return True
    except Exception:
        return False
