# ReqManage v1.0.12

Patch release: submitting or resubmitting a requirement with a
malformed `project_id` now returns a clear 400 instead of a generic
500. No feature or database schema changes.

## Changes

- A non-numeric `project_id` (e.g. a tampered or stale form post) on
  requirement create/resubmit is now treated as "project does not
  exist" with the existing explicit message, instead of an uncaught
  `int()` conversion falling into the generic 500 handler.
- A valid numeric project ID still links the requirement to that
  project exactly as before.
- New `tests/test_requirement_project_arg.py` covering the malformed
  and valid paths.

## Notes

- The packaged Windows `.exe` is built by GitHub Actions; it has
  not been run on a real Windows machine by the maintainer yet —
  please report any startup issue.

## 中文说明

补丁版：提报/重提需求时 `project_id` 非法不再笼统 500。
提交需求表单时 `project_id` 为非数字（如被改过的旧表单提交），
现在按「所选项目不存在或已停用」明确提示，不再因未捕获的
`int()` 转换落进笼统 500。合法数字项目 ID 仍正常关联。
新增 `tests/test_requirement_project_arg.py` 覆盖非法与合法两条
路径。无功能与表结构变化。Windows exe 由 Actions 打包，
尚未经真机运行验证。
