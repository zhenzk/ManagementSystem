# -*- coding: utf-8 -*-
"""WSGI 应用入口：供 Waitress / 任何 WSGI 服务器加载。"""
from app import create_app

app = create_app()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=False)
