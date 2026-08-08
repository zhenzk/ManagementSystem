# Contributing / 贡献指南

感谢你的关注！欢迎提交 Issue 与 Pull Request。
Thanks for your interest! Issues and Pull Requests are welcome.

## 开发环境 / Development Setup

```bash
git clone <repo-url>
cd manage
python -m venv .venv
.venv\Scripts\activate        # Windows
# source .venv/bin/activate   # macOS / Linux
pip install -r requirements.txt
python launch.py              # http://127.0.0.1:5000
```

## 运行测试 / Running Tests

```bash
python -m pytest tests -q
```

提交 PR 前请确保全部测试通过；新增功能请补充对应测试用例。
Please make sure all tests pass before submitting a PR, and add tests for new features.

## 代码约定 / Conventions

- 代码与注释使用 UTF-8；业务文案为中文，标识符使用英文。
  Source files are UTF-8. Business copy is in Chinese; identifiers in English.
- 架构分层：`app/views`（路由）→ `app/services`（业务逻辑）→ `app/models`（数据模型），路由层不直接写 SQL/复杂逻辑。
  Layered architecture: views → services → models. Keep routes thin.
- 数据库结构变更请在 `app/migrations.py` 中递增版本并补充迁移逻辑，保证旧库可平滑升级。
  For schema changes, bump the version in `app/migrations.py` so existing databases upgrade smoothly.
- 所有写操作（POST）必须携带 CSRF token（`static/js/csrf.js` 自动注入）；新增异步请求请带上 `X-CSRF-Token` 头。
  All POST forms are CSRF-protected; include the `X-CSRF-Token` header for custom fetch calls.

## 提交规范 / Commit Style

建议格式：`类型: 简述`（如 `fix: 修复报表导出乱码`、`feat: 看板支持分页`）。
Suggested format: `type: summary` (e.g. `fix: ...`, `feat: ...`, `docs: ...`).
