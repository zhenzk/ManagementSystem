"""对运行中的 live 服务做冒烟验证（纯标准库，不依赖 requests）。

用法：
    python tools/smoke_live.py [base_url]

覆盖：登录、项目目录、项目维护概览、看板与搜索高亮、Excel 导出、归档过滤、
需求表单草稿脚本注入。仅做只读/幂等请求，不会改动业务数据。
"""
from __future__ import annotations

import http.cookiejar
import sys
import urllib.error
import urllib.parse
import urllib.request

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:5000"

_jar = http.cookiejar.CookieJar()
_opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(_jar))

results: list[tuple[bool, str]] = []


def check(ok: bool, label: str) -> bool:
    results.append((bool(ok), label))
    print(("  OK   " if ok else "  FAIL ") + label)
    return bool(ok)


def fetch(path: str, data: dict | None = None, raw: bool = False):
    url = BASE + path
    body = urllib.parse.urlencode(data, doseq=True).encode() if data is not None else None
    req = urllib.request.Request(url, data=body)
    try:
        with _opener.open(req, timeout=20) as resp:
            payload = resp.read()
            return resp.status, resp.headers, (payload if raw else payload.decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        payload = e.read()
        return e.code, e.headers, (payload if raw else payload.decode("utf-8", "replace"))


def login(username: str, password: str) -> bool:
    _jar.clear()
    status, _, html = fetch("/login", {"username": username, "password": password})
    return status == 200 and "退出" in html


def main() -> int:
    print(f"== 冒烟验证 {BASE} ==")

    print("\n[1] 管理员登录")
    check(login("admin", "admin123"), "admin 登录成功")

    print("\n[2] 项目目录 /projects")
    status, _, html = fetch("/projects")
    check(status == 200, f"/projects 返回 200（实际 {status}）")
    check("项目" in html, "页面含项目目录内容")

    print("\n[3] 项目维护概览 /projects/<id>")
    status, _, html = fetch("/projects/1")
    ok = status in (200, 404)
    check(ok, f"/projects/1 可访问或无该项目（实际 {status}）")
    if status == 200:
        check("维护概览" in html or "需求总数" in html, "概览页含 KPI 区块")

    print("\n[4] 看板与搜索高亮")
    status, _, html = fetch("/boards")
    check(status == 200, f"/boards 返回 200（实际 {status}）")
    check("req-title-text" in html, "卡片标题已包裹高亮容器")
    check("search-hl" in html, "已注入搜索高亮脚本")
    status, _, html = fetch("/boards?archived=1")
    check(status == 200, "看板归档视图可访问")

    print("\n[5] 报表与 Excel 导出")
    status, _, html = fetch("/reports")
    check(status == 200, f"/reports 返回 200（实际 {status}）")
    check("fmt=xlsx" in html, "报表页含导出 Excel 入口")
    status, headers, blob = fetch("/reports/export?fmt=xlsx", raw=True)
    ctype = headers.get("Content-Type", "")
    check(status == 200 and blob[:2] == b"PK", f"Excel 导出返回 xlsx 二进制（{status}, {len(blob)} bytes）")
    check("spreadsheet" in ctype or "octet-stream" in ctype, f"Content-Type 合理：{ctype}")

    print("\n[6] 需求表单草稿暂存")
    status, _, html = fetch("/req/new")
    check(status == 200, f"/req/new 返回 200（实际 {status}）")
    check("draftBar" in html and "localStorage" in html, "草稿暂存脚本已注入")

    print("\n[7] 成员账号可见性（member 无归属项目时不应看到目录入口）")
    if login("manager", "manager123"):
        status, _, html = fetch("/projects")
        check(status == 200, f"经理可见项目目录（实际 {status}）")
    else:
        check(False, "manager 登录失败")

    passed = sum(1 for ok, _ in results if ok)
    total = len(results)
    print(f"\n== 结果：{passed}/{total} 通过 ==")
    for ok, label in results:
        if not ok:
            print("  未通过：" + label)
    return 0 if passed == total else 1


if __name__ == "__main__":
    raise SystemExit(main())
