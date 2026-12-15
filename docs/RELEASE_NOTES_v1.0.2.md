# ReqManage v1.0.2

Patch release: SQLAlchemy 2.0 API migration. No user-facing feature
changes and no database schema changes.

## Changes

- All 14 `Model.query.get_or_404(...)` call sites (admin, claims,
  requirements, tasks views and the template service) now use the
  Flask-SQLAlchemy 3 / SQLAlchemy 2.0 form `db.get_or_404(Model, id)`.
  The legacy `Query.get()` path emitted `LegacyAPIWarning` on every
  affected request and is removed in SQLAlchemy 2.0's future API;
  behaviour is unchanged (same 404 on missing rows).
- Full test suite: 123 passed, and the 21 `LegacyAPIWarning`s from
  v1.0.1 are gone.

## Notes

- The packaged Windows `.exe` is built by GitHub Actions on tag push;
  it has not been run on a real Windows machine by the maintainer yet —
  please report any startup issue.

## 中文说明

补丁版：14 处 `Model.query.get_or_404(...)` 迁移到 Flask-SQLAlchemy 3 /
SQLAlchemy 2.0 的 `db.get_or_404(Model, id)`，消除 v1.0.1 测试中的 21 条
`LegacyAPIWarning`，行为不变（查不到仍 404），无功能与表结构变化。
Windows exe 由 Actions 打包，尚未经真机运行验证，有启动问题请提 issue。
