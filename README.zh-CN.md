# ReqManage — 数字化需求管理系统

[English](README.md)

基于 **Flask + SQLite/PostgreSQL + 服务端渲染** 的轻量需求全生命周期管理平台。面向内网团队（工厂、车间、中小型工程团队），用可追溯、带权限管控的流程替代零散表格、口头对接和微信群提需求——零外部服务依赖，双击即可运行。

覆盖全流程：**需求提报 → 经理审核 → 需求池 → 多人协同认领 → 角色分工 → 多看板跟踪 → 日报/周报导出 → 登录 IP 全程溯源**。

## 功能特性

- **需求生命周期**：提报（标题/分类/优先级/项目/截止日期）、经理审核（通过进需求池 / 驳回填原因可重提）、撤回、软删除回收站、归档
- **多人协同认领**：首个认领者自动成为主认领人；协同认领须主认领人或经理确认，认领人/时间全程留痕不可篡改
- **子任务分工**：责任人 + 角色标签（前端/后端/测试/设计/运维/自定义）+ 交付标准 + 截止时间，全员公示
- **五大看板**：需求收集 / 已通过需求池 / 进行中 / 已完成 / 延期待整改，支持搜索、状态、优先级、分类、项目、工厂、负责人、日期多维筛选与关键词高亮
- **报表**：每日/每周进度报表、人员工作量统计，一键导出 CSV **及带格式 Excel（xlsx）**；工厂维度聚合报表
- **BI 数据大屏**：全屏深色看板（KPI、状态/优先级环形图、分类分布、工厂对比、逾期清单），60 秒自动刷新，纯服务端 SVG 无外网依赖，适合会议室投屏
- **组织与权限**：三级角色（成员/经理/管理员）、经理审核范围（所有项目/仅指派项目）、工厂数据隔离、项目成员跨厂可见
- **协作**：楼中楼评论、附件（仅认证下载）、站内通知、逾期催办（24 小时防重复）
- **安全基线**：全站写操作 CSRF 防护、登录失败锁定、密保找回、首次强制改密、登录 IP + 操作日志全量审计
- **移动端快速提报**：大控件精简页面，适合车间现场使用
- **部署**：Waitress 生产级 WSGI 服务，或 PyInstaller 单文件 exe（免安装，拷贝即用）

## 界面截图

| 登录页 | 仪表盘 |
|---|---|
| ![登录](docs/screenshots/01-login.png) | ![仪表盘](docs/screenshots/02-dashboard.png) |

| 需求看板 | 需求详情 |
|---|---|
| ![看板](docs/screenshots/03-boards.png) | ![详情](docs/screenshots/04-requirement-detail.png) |

| 进度报表 | 工厂报表 |
|---|---|
| ![进度报表](docs/screenshots/05-reports.png) | ![工厂报表](docs/screenshots/06-factory-report.png) |

| BI 数据大屏 | 移动端快速提报 |
|---|---|
| ![BI 大屏](docs/screenshots/07-bi.png) | ![移动端](docs/screenshots/08-mobile.png) |

## 技术栈

| 层 | 选型 |
|---|---|
| 后端 | Python 3.8+ / Flask 3 / Flask-SQLAlchemy / Flask-Login |
| 数据库 | SQLite（默认零配置）或 PostgreSQL |
| 前端 | 服务端 Jinja2 模板 + Bootstrap 5（本地打包，无 CDN） |
| 图表 | 纯服务端 SVG（无 JS 图表库） |
| 服务器 | Waitress（生产）/ PyInstaller 单文件 exe |
| 测试 | pytest（80+ 用例） |

## 快速开始

### 方式 A — 源码运行（Windows）

```bash
git clone <repo-url>
cd manage
pip install -r requirements.txt
python launch.py        # 启动 http://127.0.0.1:5000 并自动打开浏览器
```

或直接双击 `启动系统.bat`（首次运行自动安装依赖）。

### 方式 B — Docker PostgreSQL（团队使用推荐）

```bash
docker run -d --name req-manage-pg -p 5432:5432 \
  -e POSTGRES_USER=postgres -e POSTGRES_PASSWORD=postgres \
  -e POSTGRES_DB=req_manage \
  -v req-manage-pg-data:/var/lib/postgresql/data postgres:16
```

然后创建 `.env`（参考 `.env.example`）：

```env
REQ_MANAGE_DB_URI=postgresql+psycopg2://postgres:postgres@localhost:5432/req_manage
REQ_MANAGE_SECRET_KEY=<一串足够长的随机密钥>
```

首次启动自动建表并写入默认账号，无需手工初始化。

### 默认账号（首次登录后请立即修改）

| 账号 | 密码 | 角色 |
|---|---|---|
| `admin` | `admin123` | 系统管理员 |
| `manager` | `manager123` | 项目经理 |

同一局域网内同事访问 `http://你的电脑IP:5000` 即可使用。

### 演示数据（可选）

```bash
python tools/seed_demo.py
REQ_MANAGE_DB_URI=sqlite:///demo.db python launch.py
# 登录：zhangwei / demo1234（经理） 或 admin / demo1234（管理员）
```

## 配置项

通过环境变量或 `.env` 文件配置：

| 变量 | 默认值 | 说明 |
|---|---|---|
| `REQ_MANAGE_DB_URI` | `sqlite:///data.db` | 数据库连接串（SQLite 或 PostgreSQL） |
| `REQ_MANAGE_SECRET_KEY` | 开发默认值 | **生产环境务必设置强随机密钥** |
| `REQ_MANAGE_CSRF` | `1` | 设为 `0` 关闭 CSRF 防护（不建议） |

## 核心流程

1. **提需求**：任何人点「新建需求」→ 进入需求收集看板（待经理审核）
2. **经理审核**：通过（进需求池）或驳回（填原因，提交人可修改后重新提报）
3. **认领**：第一个认领的人自动成为主认领人；后续成员申请协同认领，须主认领人（或经理）确认
4. **分工**：主认领人/经理拆分子任务，指定责任人、角色、交付标准、截止时间
5. **推进**：责任人随时更新子任务状态和进度；全部完成后主认领人/经理点「标记需求完成」
6. **汇报**：进度报表选每日/每周 → 一键导出 CSV/Excel；普通成员仅可导个人报表，经理可导全员报表
7. **溯源**：经理/管理员在「日志」页查看每个人的登录 IP、登录/退出时间、设备及全部操作记录

## 权限矩阵

| 功能 | 普通成员 | 项目经理 | 管理员 |
|---|:---:|:---:|:---:|
| 提交需求 / 查看看板 | ✅ | ✅ | ✅ |
| 认领需求 / 更新自己任务进度 | ✅ | ✅ | ✅ |
| 审核需求（通过/驳回） | ❌ | ✅ | ✅ |
| 确认协同认领申请 | 仅主认领人 | ✅ | ✅ |
| 拆分子任务 / 分配角色 | 仅主认领人 | ✅ | ✅ |
| 导出个人报表 | ✅ | ✅ | ✅ |
| 导出全员报表（含工作量） | ❌ | ✅ | ✅ |
| 查看登录 IP / 操作日志 | ❌ | ✅ | ✅ |
| 用户账号管理 | ❌ | ❌ | ✅ |

## 数据与备份

- **SQLite 模式**：复制 `data.db`（附件另需复制 `uploads/` 目录）。删除 `data.db` 后重启 = 恢复出厂。
- **PostgreSQL 模式**：每日执行 `python scripts/backup.py`（封装 `pg_dump`；本机无 pg 客户端时会打印 `docker exec` 备用命令）。
- **自动催办**：将 `python scripts/remind.py` 加入系统计划任务 / cron，即可每日自动催办逾期需求。

## 项目结构

```
manage/
├── app/
│   ├── __init__.py        # 应用工厂（扩展、种子数据、CSRF 钩子）
│   ├── config.py          # 环境变量驱动的配置
│   ├── csrf.py            # 轻量 CSRF 防护（同步器令牌模式）
│   ├── migrations.py      # 版本化、可重放的数据库迁移
│   ├── models/            # SQLAlchemy 数据模型（用户、需求、认领……）
│   ├── services/          # 业务逻辑层（认证、报表、可见性……）
│   └── views/             # Flask 蓝图（路由保持轻量）
├── templates/             # Jinja2 页面模板
├── static/                # 本地打包的 Bootstrap、应用 CSS/JS（无 CDN）
├── scripts/               # backup.py / remind.py（计划任务脚本）
├── tools/                 # seed_demo.py（演示数据）、smoke_live.py
├── tests/                 # pytest 测试套件（80+ 用例）
├── launch.py              # Waitress 启动器 + 自动打开浏览器
└── requirements.txt
```

## 参与开发

```bash
python -m pytest tests -q     # 运行完整测试套件
```

代码约定见 [CONTRIBUTING.md](CONTRIBUTING.md)。

## 迭代路线

- [ ] 看板分页 / 虚拟滚动
- [ ] 通知按类型聚合 / 批量已读
- [ ] 报表环比趋势图
- [ ] 需求依赖 / 阻塞关系
- [ ] 按工厂/项目配置逾期 SLA 规则
- [ ] 企微 / 钉钉 Webhook 主动推送（接口已预留，默认关闭）
- [ ] SSO / LDAP 内网域账号登录
- [ ] Playwright E2E 测试

## 开源协议

[MIT](LICENSE)
