# -*- coding: utf-8 -*-
"""免安装启动器：生产级 WSGI 服务（Waitress）+ 自动打开浏览器。

- 双击 启动系统.bat 即运行；本文件也可直接 `python launch.py`。
- 优先用 Waitress（多线程、并发友好，避免 Flask 开发服务器在多用户下的 database is locked）。
- 未安装 waitress 时自动回退到 Flask 开发服务器，并提示安装。
- 启动后自动打开默认浏览器访问 http://127.0.0.1:5000 。
"""
import os
import sys
import time
import threading
import webbrowser

HOST = "0.0.0.0"
PORT = 5000
LOCAL_URL = f"http://127.0.0.1:{PORT}"


def _open_browser():
    # 等服务器起来再开浏览器
    time.sleep(1.5)
    try:
        webbrowser.open(LOCAL_URL)
    except Exception:
        pass


def main():
    # 把项目根目录加入 sys.path，保证 `import app` 可用（双击 .bat / 打包 exe 均适用）
    base = os.path.dirname(os.path.abspath(__file__))
    if base not in sys.path:
        sys.path.insert(0, base)

    from app import create_app
    app = create_app()

    threading.Thread(target=_open_browser, daemon=True).start()

    try:
        from waitress import serve
        print("=" * 56)
        print("  数字化需求管理系统（Waitress 生产模式）已启动")
        print(f"  本机访问：{LOCAL_URL}")
        print("  局域网同事访问：http://<本机IP>:5000")
        print("  按 Ctrl+C 停止服务")
        print("=" * 56)
        serve(app, host=HOST, port=PORT, threads=8, ident="ReqManage")
    except ImportError:
        print("未检测到 waitress，回退到 Flask 开发服务器（并发能力弱）。")
        print("建议执行：pip install waitress")
        app.run(host=HOST, port=PORT, debug=False)


if __name__ == "__main__":
    main()
