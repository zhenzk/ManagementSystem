# ReqManage v1.0.9

Patch release: subtask numeric fields now validate clearly instead
of failing with a generic 500. No feature or database schema
changes.

## Changes

- Creating or updating a subtask with a non-numeric
  `estimate_hours` / `actual_hours` / `progress` (e.g. `abc`,
  `1h`, `half`) now returns a clear 400 validation message
  ("预估工时必须是数字" etc.) instead of a generic
  "创建子任务失败 / 更新失败" 500 from an uncaught
  `float()`/`int()` conversion.
- Negative `estimate_hours` on subtask creation is now clamped to
  0, matching the update path (previously stored as-is and
  subtracted from workload totals).
- New `tests/test_subtask_numbers.py` covering the three paths.

## Notes

- The packaged Windows `.exe` is built by GitHub Actions; it has
  not been run on a real Windows machine by the maintainer yet —
  please report any startup issue.

## 中文说明

补丁版：子任务数字字段非法时给明确校验提示，不再笼统 500。
新增/更新子任务时 `estimate_hours`/`actual_hours`/`progress`
填非数字（如 `abc`、`1h`、`half`）现在返回明确的 400 提示
（「预估工时必须是数字」等），不再因 `float()`/`int()` 未捕获
变成「创建子任务失败/更新失败」的 500；新增子任务的负预估工时
夹紧到 0，与更新路径一致（此前原样存入、会从工作量汇总里
扣减）。新增 `tests/test_subtask_numbers.py` 覆盖三条路径。
无功能与表结构变化。Windows exe 由 Actions 打包，尚未经真机
运行验证。
