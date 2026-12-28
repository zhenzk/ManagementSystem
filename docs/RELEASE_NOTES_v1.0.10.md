# ReqManage v1.0.10

Patch release: board ID filter parameters now tolerate malformed
values instead of failing with a generic 500. No feature or
database schema changes.

## Changes

- Opening the board with a non-numeric `project_id`, `factory_id`
  or `assignee_id` query parameter (e.g. a hand-edited or stale
  bookmarked URL like `/boards?project_id=abc`) now ignores that
  filter and shows the board, instead of a 500 from an uncaught
  `int()` conversion in `requirement_repo.filtered()`. This
  matches the fallback behaviour already used by the report pages
  (v1.0.8).
- Valid numeric IDs filter exactly as before, including the rule
  that `factory_id` only narrows the existing visible scope.
- New `tests/test_board_filter_args.py` covering the malformed
  and valid paths.

## Notes

- The packaged Windows `.exe` is built by GitHub Actions; it has
  not been run on a real Windows machine by the maintainer yet —
  please report any startup issue.

## 中文说明

补丁版：看板 ID 筛选参数非法时忽略该筛选，不再笼统 500。
打开看板时 `project_id`/`factory_id`/`assignee_id` 查询参数为
非数字（如手工改过的旧书签 `/boards?project_id=abc`），现在
忽略该筛选正常显示看板，不再因 `requirement_repo.filtered()`
里未捕获的 `int()` 转换变成 500，与报表页（v1.0.8）的回退
口径一致。合法数字 ID 的筛选行为不变，`factory_id` 只收窄
已有可见范围的规则不变。新增 `tests/test_board_filter_args.py`
覆盖非法与合法两条路径。无功能与表结构变化。Windows exe 由
Actions 打包，尚未经真机运行验证。
