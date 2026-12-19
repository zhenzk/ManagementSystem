# ReqManage — Lightweight Requirement Management System

<p align="center">
  <img src="docs/assets/banner.svg" alt="ReqManage banner" width="100%">
</p>

<p align="center">
  <img alt="CI" src="https://img.shields.io/badge/CI-GitHub%20Actions-2088FF">
  <img alt="Python" src="https://img.shields.io/badge/python-3.10%2B-blue">
  <img alt="Flask" src="https://img.shields.io/badge/flask-3.x-black">
  <img alt="License" src="https://img.shields.io/badge/license-MIT-green">
</p>

<p align="center">
  <a href="README.zh-CN.md">中文文档</a> ·
  <a href="#quick-start">Quick Start</a> ·
  <a href="docs/用户操作手册.md">User Manual (中文)</a> ·
  <a href="docs/DEPLOYMENT.md">Deployment</a> ·
  <a href="docs/RELEASE_NOTES_v1.0.0.md">Release Notes</a> ·
  <a href="SECURITY.md">Security</a> ·
  <a href="CONTRIBUTING.md">Contributing</a>
</p>

A lightweight, self-hosted requirement lifecycle management platform built with **Flask + SQLite/PostgreSQL + server-side rendering**. Designed for intranet teams (factories, workshops, small engineering groups) that want to replace scattered spreadsheets and chat-group requests with a traceable, role-based workflow — zero external services required.

Covers the full lifecycle: **Submit → Manager Review → Requirement Pool → Multi-person Claiming → Task Breakdown → Kanban Tracking → Daily/Weekly Reports → Full Audit Trail**.

## Features

- **Requirement lifecycle** — submission (title/category/priority/project/deadline), manager review (approve → pool, reject with reason → re-submit), withdraw, soft-delete with recycle bin, archive
- **Collaborative claiming** — first claimant becomes the leader; collaborators must be confirmed by the leader or a manager. Every claim is timestamped and immutable
- **Task breakdown** — subtasks with assignee, role tag (frontend/backend/QA/design/ops/custom), deliverable criteria and deadline, visible to everyone
- **Five kanban boards** — Inbox / Pool / In Progress / Done / Overdue, with multi-dimensional filtering (search, status, priority, category, project, factory, assignee, date) and keyword highlighting
- **Reports** — daily/weekly progress reports, per-person workload, one-click CSV **and formatted Excel (xlsx)** export; factory-level aggregated reports
- **BI dashboard** — full-screen dark board (KPIs, status/priority donuts, category distribution, factory comparison, overdue list), auto-refreshing every 60 s, pure server-side SVG, no external assets — ideal for meeting-room projection
- **Organization & permissions** — 3 roles (member / manager / admin), manager review scope (all projects vs. assigned only), factory-level data isolation, project membership for cross-factory visibility
- **Collaboration** — threaded comments, attachments (authenticated download only), in-app notifications, overdue reminders with 24 h cooldown
- **Security baseline** — CSRF protection on all state-changing requests, login lockout, security-question password recovery, forced password change, full login IP + operation audit logs
- **Mobile quick submit** — simplified large-control page for on-site (workshop) reporting
- **Deployment** — Waitress production WSGI server, or a single-file Windows `.exe` (PyInstaller) that runs with zero installation

## Screenshots

| Login | Dashboard |
|---|---|
| ![Login](docs/screenshots/01-login.png) | ![Dashboard](docs/screenshots/02-dashboard.png) |

| Kanban Boards | Requirement Detail |
|---|---|
| ![Boards](docs/screenshots/03-boards.png) | ![Detail](docs/screenshots/04-requirement-detail.png) |

| Progress Report | Factory Report |
|---|---|
| ![Reports](docs/screenshots/05-reports.png) | ![Factory Reports](docs/screenshots/06-factory-report.png) |

| BI Dashboard | Mobile Quick Submit |
|---|---|
| ![BI](docs/screenshots/07-bi.png) | ![Mobile](docs/screenshots/08-mobile.png) |

| Showcase Page |
|---|
| ![Showcase](docs/screenshots/09-showcase.png) |

## Tech Stack

| Layer | Choice |
|---|---|
| Backend | Python 3.10+ / Flask 3 / Flask-SQLAlchemy / Flask-Login |
| Database | SQLite (default, zero-config) or PostgreSQL |
| Frontend | Server-side Jinja2 templates + Bootstrap 5 (vendored, no CDN) |
| Charts | Pure server-side SVG (no JavaScript chart libraries) |
| Server | Waitress (production) / PyInstaller single-file exe |
| Tests | pytest (80+ cases) |

## Quick Start

### Option A — Run from source (Windows)

```bash
git clone <repo-url>
cd manage
pip install -r requirements.txt
python launch.py        # serves http://127.0.0.1:5000 and opens the browser
```

Or simply double-click `启动系统.bat` (installs dependencies on first run).

### Option B — Docker Compose (recommended for teams)

```bash
git clone <repo-url>
cd manage
docker compose up -d --build
# open http://127.0.0.1:5000
```

This starts the Flask/Waitress application and PostgreSQL 16. Uploaded attachments are persisted in the `reqmanage_uploads` volume and PostgreSQL data in `reqmanage_pg_data`.

Before production use, edit `docker-compose.yml` and replace `REQ_MANAGE_SECRET_KEY` and database password values.

### Option C — External PostgreSQL

Start a PostgreSQL instance yourself, then create a `.env` file (see `.env.example`):

```env
REQ_MANAGE_DB_URI=postgresql+psycopg2://postgres:postgres@localhost:5432/req_manage
REQ_MANAGE_SECRET_KEY=<a-long-random-string>
```

Tables and seed accounts are created automatically on first launch.

### Default accounts (change immediately after first login)

| Account | Password | Role |
|---|---|---|
| `admin` | `admin123` | System administrator |
| `manager` | `manager123` | Project manager |

Teammates on the same LAN can access `http://<your-ip>:5000`.

### Demo data (optional)

```bash
python tools/seed_demo.py
REQ_MANAGE_DB_URI=sqlite:///demo.db python launch.py
# login: zhangwei / demo1234  (manager)  or  admin / demo1234 (admin)
```

## Configuration

All configuration is via environment variables or a `.env` file:

| Variable | Default | Description |
|---|---|---|
| `REQ_MANAGE_DB_URI` | `sqlite:///data.db` | SQLAlchemy database URI (SQLite or PostgreSQL) |
| `REQ_MANAGE_SECRET_KEY` | auto-generated into `.secret_key` on first start | **Set one strong random key for multi-instance production** |
| `REQ_MANAGE_CSRF` | `1` | Set `0` to disable CSRF protection (only for trusted tests/dev) |
| `REQ_MANAGE_COOKIE_SECURE` | `0` | Set `1` when served over HTTPS so session/remember cookies carry `Secure` (keep `0` for intranet HTTP, or login breaks) |

Health check endpoint: `GET /healthz` returns `{"status":"ok"}` and is used by the Docker health check.

## Core Workflow

1. **Submit** — anyone files a requirement → lands in the inbox board pending review
2. **Review** — manager approves (→ pool) or rejects with a reason (submitter may revise and re-submit)
3. **Claim** — first claimant becomes leader; collaborators apply and must be confirmed by the leader/manager
4. **Break down** — leader splits subtasks with assignee, role, deliverable and deadline
5. **Track** — assignees update status & progress; leader/manager marks the requirement done when all subtasks complete
6. **Report** — daily/weekly reports with CSV/Excel export; members export personal reports, managers export team reports
7. **Audit** — managers/admins see every user's login IP, login/logout time, device and full operation log

## Permission Matrix

| Capability | Member | Manager | Admin |
|---|:---:|:---:|:---:|
| Submit requirements / view boards | ✅ | ✅ | ✅ |
| Claim / update own task progress | ✅ | ✅ | ✅ |
| Review requirements | ❌ | ✅ | ✅ |
| Confirm collaborator claims | leader only | ✅ | ✅ |
| Break down subtasks / assign roles | leader only | ✅ | ✅ |
| Export personal report | ✅ | ✅ | ✅ |
| Export team report (with workload) | ❌ | ✅ | ✅ |
| View login IP / operation logs | ❌ | ✅ | ✅ |
| User account management | ❌ | ❌ | ✅ |

## Backup

- **SQLite mode** — copy `data.db` (and `uploads/` for attachments). Deleting `data.db` and restarting resets to factory state.
- **PostgreSQL mode** — run `python scripts/backup.py` daily (wraps `pg_dump`; prints a `docker exec` fallback if no local pg client).
- **Overdue reminders** — schedule `python scripts/remind.py` in Task Scheduler / cron for automatic daily reminders.

## Project Structure

```
manage/
├── app/
│   ├── __init__.py        # application factory (extensions, seeds, CSRF hook)
│   ├── config.py          # env-driven configuration
│   ├── csrf.py            # lightweight CSRF protection (synchronizer token)
│   ├── migrations.py      # versioned, replayable schema migrations
│   ├── models/            # SQLAlchemy models (user, requirement, claim, ...)
│   ├── services/          # business logic (auth, reports, visibility, ...)
│   └── views/             # Flask blueprints (routes stay thin)
├── templates/             # Jinja2 pages
├── static/                # vendored Bootstrap, app CSS/JS (no CDN)
├── scripts/               # backup.py / remind.py (scheduled tasks)
├── tools/                 # seed_demo.py (demo data), smoke_live.py
├── tests/                 # pytest suite (80+ cases)
├── launch.py              # Waitress launcher + auto-open browser
└── requirements.txt
```

## Development

```bash
python -m pytest tests -q     # run the full test suite
```

See [CONTRIBUTING.md](CONTRIBUTING.md) for conventions.

## Roadmap

- [ ] Kanban pagination / virtual scrolling
- [ ] Notification grouping & bulk read
- [ ] Week-over-week trend charts in reports
- [ ] Requirement dependencies (blocked-by relations)
- [ ] Configurable SLA / overdue rules per factory or project
- [ ] WeCom / DingTalk webhook push (interface reserved, off by default)
- [ ] SSO / LDAP for intranet domain accounts
- [ ] E2E tests with Playwright

## License

[MIT](LICENSE)
