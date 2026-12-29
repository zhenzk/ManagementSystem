# ReqManage v1.0.11

Patch release: creating a project with a malformed `factory_id`
form value no longer fails with a generic 500. No feature or
database schema changes.

## Changes

- Submitting the new-project form with a non-numeric `factory_id`
  (e.g. a tampered or stale form post) now creates the project
  without a factory instead of a 500 from an uncaught `int()`
  conversion in `admin.projects()`. This matches the `isdigit`
  guard the same form already applied to `owner_id`.
- A valid numeric factory ID still links the project to that
  factory exactly as before.
- New `tests/test_project_factory_arg.py` covering the malformed
  and valid paths.

## Notes

- The packaged Windows `.exe` is built by GitHub Actions; it has
  not been run on a real Windows machine by the maintainer yet —
  please report any startup issue.

## 中文说明

补丁版：新建项目时 `factory_id` 表单值非法不再笼统 500。
提交新建项目表单时 `factory_id` 为非数字（如被改过的旧表单
提交），现在按未选工厂创建项目，不再因 `admin.projects()`
里未捕获的 `int()` 转换变成 500，与同一表单 `owner_id` 已有
的 `isdigit` 守卫口径一致。合法数字工厂 ID 仍正常关联。
新增 `tests/test_project_factory_arg.py` 覆盖非法与合法两条
路径。无功能与表结构变化。Windows exe 由 Actions 打包，
尚未经真机运行验证。
