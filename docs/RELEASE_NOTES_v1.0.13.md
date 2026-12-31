# ReqManage v1.0.13

Patch release: assigning a requirement or transferring its leader
with a malformed user ID now returns a clear 400 instead of a
generic 500. No feature or database schema changes.

## Changes

- A non-numeric `assignee_id` on requirement assign is now treated
  as "assignee does not exist" with the existing explicit message,
  instead of an uncaught `int()` conversion falling into the
  generic 500 handler.
- Same guard for `new_leader_id` on leader transfer.
- Valid numeric user IDs still assign/transfer exactly as before.
- New `tests/test_assign_transfer_args.py` covering the malformed
  and valid paths.

## Notes

- The packaged Windows `.exe` is built by GitHub Actions; it has
  not been run on a real Windows machine by the maintainer yet —
  please report any startup issue.

## 中文说明

补丁版：指派需求/转移主认领人时用户 ID 非法不再笼统 500。
表单中 `assignee_id` / `new_leader_id` 为非数字（如被改过的旧
表单提交）时，现在按「被指派人不存在或已停用」/「新主认领人
不存在或已停用」明确提示，不再因未捕获的 `int()` 转换落进
笼统 500。合法数字 ID 仍正常指派/转移。新增
`tests/test_assign_transfer_args.py` 覆盖非法与合法路径。
无功能与表结构变化。Windows exe 由 Actions 打包，尚未经真机
运行验证。
