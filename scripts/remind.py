# -*- coding: utf-8 -*-
"""逾期催办脚本：供系统计划任务（如 Windows 任务计划程序 / cron）每日定时调用，
自动向所有逾期需求的提交人、主认领人发起站内催办提醒。

用法（项目根目录执行）：
    python scripts/remind.py

设计说明：
- 运行于内网，不发送邮件；仅写入站内通知（铃铛 + 列表）。
- 以系统中首位管理员身份发起催办（用于审计留痕）。
- 每条需求仅记录最近一次催办时间，便于排查；重复运行不会对同一需求重复轰炸
  （urge 本身不限制频率，但本脚本默认对全部逾期项各催办一次）。
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import create_app
from app.models import User
from app.services import reminder_service as rms


def main():
    app = create_app()
    with app.app_context():
        actor = User.query.filter_by(role="admin", active=1).first()
        if not actor:
            actor = User.query.filter_by(role="manager", active=1).first()
        if not actor:
            print("未找到管理员/经理账号，无法发起催办。")
            return
        cnt = rms.urge_all(actor)
        print(f"[{__file__}] 已催办 {cnt} 条逾期需求（发起人：{actor.display_name}）")


if __name__ == "__main__":
    main()
