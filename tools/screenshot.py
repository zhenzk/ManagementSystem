# -*- coding: utf-8 -*-
"""用 Playwright 对演示站点批量截图，输出到 docs/screenshots/。

需要演示服务在 5001 端口运行（demo.db）：
    REQ_MANAGE_DB_URI=sqlite:///demo.db python launch.py  # 或单独起 waitress
"""
import os
import sys
import time

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:5001"
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                   "docs", "screenshots")
os.makedirs(OUT, exist_ok=True)

# 复用已缓存的 Chromium（避免在线下载），路径可能随环境变化
_CHROME = r"C:/Users/l/AppData/Local/ms-playwright/chromium-1228/chrome-win64/chrome.exe"

# (文件名, 登录角色, 登录后访问路径, 是否全页截图)
SHOTS = [
    ("01-login.png", None, "/login", True),
    ("02-dashboard.png", "manager", "/", True),
    ("03-boards.png", "manager", "/boards", True),
    ("04-requirement-detail.png", "manager", None, True),   # 需求详情：登录后取第一个进行中
    ("05-reports.png", "manager", "/reports", True),
    ("06-factory-report.png", "manager", "/reports/factory", True),
    ("07-bi.png", "manager", "/bi", True),
    ("08-mobile.png", "manager", "/m/new", True),
]


def login(page, role):
    if role is None:
        return
    page.goto(f"{BASE}/login", wait_until="networkidle")
    page.fill('input[name="username"]', "admin" if role == "admin" else "zhangwei")
    page.fill('input[name="password"]', "demo1234")
    page.click('button[type="submit"]')
    page.wait_for_load_state("networkidle")


def shot(page, name, full=True):
    path = os.path.join(OUT, name)
    page.screenshot(path=path, full_page=full)
    print("saved", path)


def main():
    with sync_playwright() as p:
        launch_kwargs = {"headless": True}
        if os.path.exists(_CHROME):
            launch_kwargs["executable_path"] = _CHROME
        browser = p.chromium.launch(**launch_kwargs)
        ctx = browser.new_context(viewport={"width": 1440, "height": 900},
                                  device_scale_factor=2)
        page = ctx.new_page()
        # 登录页
        page.goto(f"{BASE}/login", wait_until="networkidle")
        time.sleep(0.4)
        shot(page, "01-login.png", full=False)

        # 经理登录
        login(page, "manager")
        page.wait_for_load_state("networkidle")

        def goto_and_shot(name, path, full=True, wait_extra=0.4):
            page.goto(f"{BASE}{path}", wait_until="networkidle")
            time.sleep(wait_extra)
            shot(page, name, full=full)

        goto_and_shot("02-dashboard.png", "/", full=True)
        goto_and_shot("03-boards.png", "/boards", full=True)
        # 需求详情：从看板点进第一个数字 ID 的需求链接（避开"新建需求"按钮）
        try:
            page.goto(f"{BASE}/boards", wait_until="networkidle")
            time.sleep(0.4)
            link = None
            try:
                import re
                html = page.content()
                m = re.search(r'href="/req/(\d+)"[\s\S]{0,400}?生产数据实时采集看板', html)
                if m:
                    link = f"/req/{m.group(1)}"
                if not link:
                    m2 = re.search(r'href="(/req/\d+)"', html)
                    if m2:
                        link = m2.group(1)
            except Exception as e:
                print("link parse:", e)
            if link:
                page.goto(f"{BASE}{link}", wait_until="networkidle")
                time.sleep(0.5)
                shot(page, "04-requirement-detail.png", full=True)
            else:
                print("detail fallback: no /req/<id> link on boards")
        except Exception as e:
            print("detail fallback:", e)
        goto_and_shot("05-reports.png", "/reports", full=True)
        goto_and_shot("06-factory-report.png", "/reports/factory", full=True)
        goto_and_shot("07-bi.png", "/bi", full=False)
        goto_and_shot("08-mobile.png", "/m/new", full=True)

        # 管理员：用户管理页（可选补充）
        # ctx2 = browser.new_context(viewport={"width":1440,"height":900})
        # ...

        browser.close()
    print("done")


if __name__ == "__main__":
    main()
