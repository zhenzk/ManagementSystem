# Deployment Guide / 部署指南

This guide covers common deployment modes for ReqManage.

本文档说明 ReqManage 的常见部署方式。

## 1. Run from source / 源码运行

### Requirements / 环境要求

- Python 3.10+
- Windows / Linux / macOS
- SQLite by default, PostgreSQL optional

### Steps / 步骤

```bash
git clone <repo-url>
cd manage
python -m venv .venv
.venv\Scripts\activate        # Windows
# source .venv/bin/activate   # Linux / macOS
pip install -r requirements.txt
python launch.py
```

Open:

```text
http://127.0.0.1:5000
```

Default accounts:

| Account | Password | Role |
|---|---|---|
| admin | admin123 | administrator |
| manager | manager123 | project manager |

Change the default passwords immediately after first login.

首次登录后请立即修改默认密码。

## 2. Docker Compose (recommended) / Docker Compose（推荐）

```bash
git clone <repo-url>
cd manage
docker compose up -d --build
```

Open:

```text
http://127.0.0.1:5000
```

The compose stack includes:

- `app`: Flask + Waitress
- `db`: PostgreSQL 16 Alpine
- `reqmanage_pg_data`: PostgreSQL persistent volume
- `reqmanage_uploads`: attachment persistent volume

Before production, edit `docker-compose.yml` and change:

```yaml
REQ_MANAGE_SECRET_KEY: change-me-to-a-long-random-secret
POSTGRES_PASSWORD: postgres
REQ_MANAGE_DB_URI: postgresql+psycopg2://postgres:postgres@db:5432/req_manage
```

生产使用前，请修改 `REQ_MANAGE_SECRET_KEY` 和数据库密码。

## 3. External PostgreSQL / 外部 PostgreSQL

Create `.env` from `.env.example`:

```env
REQ_MANAGE_DB_URI=postgresql+psycopg2://user:password@host:5432/req_manage
REQ_MANAGE_SECRET_KEY=a-long-random-secret
REQ_MANAGE_CSRF=1
```

Then run:

```bash
python launch.py
```

Tables and seed accounts are created automatically on first launch.

首次启动会自动建表并创建默认账号。

## 4. Health check / 健康检查

ReqManage exposes:

```text
GET /healthz
```

Expected response:

```json
{"status":"ok"}
```

Dockerfile uses this endpoint as its `HEALTHCHECK`.

## 5. Backups / 备份

### SQLite mode

Back up:

- `data.db`
- `uploads/`

Example:

```bash
python scripts/backup.py
```

### PostgreSQL mode

Use:

```bash
python scripts/backup.py
```

The script wraps `pg_dump`. If `pg_dump` is not installed locally, it prints a Docker fallback command.

## 6. Scheduled overdue reminders / 定时逾期催办

Run manually:

```bash
python scripts/remind.py
```

Recommended: add it to Windows Task Scheduler or cron.

建议加入 Windows 计划任务或 Linux cron。

## 7. Reverse proxy / 反向代理

For internet-facing or cross-network deployments, place ReqManage behind HTTPS.

Example Nginx snippet:

```nginx
server {
    listen 80;
    server_name reqmanage.example.com;

    location / {
        proxy_pass http://127.0.0.1:5000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

For production, enable TLS with Certbot or your internal certificate authority.

生产环境请启用 HTTPS。

## 8. Troubleshooting / 故障排查

### Cannot log in with default accounts

- Make sure the database was created by the current version
- If using an old `data.db`, default passwords may have been changed
- Delete the local development database only if you do not need its data

### PostgreSQL connection failed

Check:

- `REQ_MANAGE_DB_URI`
- Hostname (`db` inside Docker Compose, `localhost` outside Docker)
- Database user / password
- Firewall / network connectivity

### Attachments cannot be downloaded

Check:

- `uploads/` volume/directory exists
- The app process has read/write permission
- Attachments must be downloaded through `/attachment/<id>/download`; they are intentionally not served from `static/`

### Docker app is unhealthy

Check:

```bash
docker compose logs app
docker compose ps
curl http://127.0.0.1:5000/healthz
```

### Database is locked (SQLite)

For multi-user teams, PostgreSQL is recommended. SQLite is best for local trials and very small teams.

多人并发团队建议使用 PostgreSQL；SQLite 更适合本机试用或很小团队。
