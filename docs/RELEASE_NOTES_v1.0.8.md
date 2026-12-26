# ReqManage v1.0.8

Patch release: malformed report query parameters no longer turn the
workload, schedule and report pages into a 500. No feature or
database schema changes.

## Changes

- `/workload` and `/schedule` guard the `weeks` parameter: a
  non-numeric value (`?weeks=abc`) falls back to the default window
  instead of raising `ValueError` from `int()`.
- `/reports` and `/reports/export` guard `person` and `day`: a
  non-numeric `person` means "everyone" for manager/admin, and a
  malformed `day` falls back to today instead of failing in
  `strptime`.
- New `tests/test_report_args.py` covering the malformed-parameter
  paths on all four routes.

## Notes

- The packaged Windows `.exe` is built by GitHub Actions; it has
  not been run on a real Windows machine by the maintainer yet —
  please report any startup issue.

## 中文说明

补丁版：报表类页面查询参数非法时不再 500。`/workload`、`/schedule`
的 `weeks` 非数字（如 `?weeks=abc`）回退默认窗口；`/reports` 与
`/reports/export` 的 `person` 非数字对经理/管理员按「全员」处理，
`day` 格式非法回退今天。新增 `tests/test_report_args.py` 覆盖四条
路由。无功能与表结构变化。Windows exe 由 Actions 打包，尚未经真机
运行验证。
