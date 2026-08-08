# -*- coding: utf-8 -*-
"""入口：python app.py 启动数字化需求管理系统（首次启动自动建库 + 种子账号）。"""
from app import create_app

app = create_app()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=False)
