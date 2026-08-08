# -*- coding: utf-8 -*-
"""数据库热备份脚本（内网部署推荐每日执行一次，或纳入任务计划程序）。

支持两种后端：
- SQLite（默认）：使用 sqlite3.backup() 在线一致快照，服务运行时也能安全备份（含 WAL）。
- PostgreSQL：通过 pg_dump 导出自定义格式（.dump），可用 pg_restore 还原。

运行方式：
    python scripts/backup.py
或（模块方式）
    python -m scripts.backup

说明：
- 备份存入 backups/，文件名带时间戳，默认保留最近 30 份。
- 后端由环境变量 REQ_MANAGE_DB_URI 决定（postgresql* 走 pg 分支，其余走 sqlite）。
- 若 PostgreSQL 客户端不在 PATH（例如 pg 跑在 Docker 中本机未装客户端），脚本会
  打印一条 docker exec 备用命令，按提示执行即可。
"""
import os
import glob
import datetime
import subprocess
import sqlite3

try:
    from urllib.parse import urlparse
except ImportError:  # pragma: no cover
    from urlparse import urlparse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "data.db")
DST_DIR = os.path.join(ROOT, "backups")
KEEP = 30


def _db_uri():
    return os.environ.get("REQ_MANAGE_DB_URI", "")


def _is_postgres(uri):
    return uri.startswith("postgresql") or uri.startswith("postgres://")


def _prune():
    files = sorted(glob.glob(os.path.join(DST_DIR, "*.db")) +
                   glob.glob(os.path.join(DST_DIR, "*.dump")))
    for old in files[:-KEEP]:
        try:
            os.remove(old)
            print("清理旧备份：%s" % old)
        except OSError:
            pass


def _backup_sqlite():
    if not os.path.exists(SRC):
        print("未找到 data.db，跳过 SQLite 备份")
        return
    os.makedirs(DST_DIR, exist_ok=True)
    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    dst = os.path.join(DST_DIR, "data_%s.db" % ts)

    src = sqlite3.connect(SRC)
    try:
        with sqlite3.connect(dst) as b:
            src.backup(b)
    finally:
        src.close()
    print("[SQLite] 备份完成：%s" % dst)
    _prune()


def _backup_postgres():
    uri = _db_uri()
    # postgresql+psycopg2://user:pass@host:port/dbname -> pg_dump 用 postgresql://
    parsed = urlparse(uri)
    dbname = parsed.path.lstrip("/") or "req_manage"
    host = parsed.hostname or "localhost"
    port = str(parsed.port or 5432)
    user = parsed.username or "postgres"
    password = parsed.password or ""

    os.makedirs(DST_DIR, exist_ok=True)
    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    dst = os.path.join(DST_DIR, "pg_%s.dump" % ts)

    env = dict(os.environ)
    env["PGPASSWORD"] = password
    # -F c：自定义格式，压缩且支持并行还原
    cmd = ["pg_dump", "-h", host, "-p", port, "-U", user, "-d", dbname,
           "-F", "c", "-f", dst]
    try:
        subprocess.run(cmd, env=env, check=True)
        print("[PostgreSQL] 备份完成：%s" % dst)
        _prune()
    except FileNotFoundError:
        print("未在 PATH 找到 pg_dump（本机可能未装 PostgreSQL 客户端）。")
        print("若 PostgreSQL 运行在 Docker 中，请改用以下命令：")
        print('  docker exec -t req-manage-pg pg_dump -U %s -d %s -F c > %s'
              % (user, dbname, dst))
        raise SystemExit(1)
    except subprocess.CalledProcessError as e:
        print("pg_dump 失败（退出码 %s）" % e.returncode)
        raise SystemExit(1)


def main():
    uri = _db_uri()
    if _is_postgres(uri):
        _backup_postgres()
    else:
        _backup_sqlite()


if __name__ == "__main__":
    main()
