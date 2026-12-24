# ReqManage v1.0.7

Patch release: a tampered or corrupted session user id no longer
turns every page into a 500. No feature or database schema changes.

## Changes

- `load_user` now guards the session `_user_id`: a non-numeric value
  (tampered cookie, stale session from another deployment) is
  treated as logged out instead of raising `ValueError` from
  `int()` inside the user loader, which previously made every
  request fail with a 500 until the cookie was cleared manually.
- New `tests/test_user_loader.py` (tampered id and unknown numeric
  id both land on the logged-out path, never 500).

## Notes

- The packaged Windows `.exe` is built by GitHub Actions; it has
  not been run on a real Windows machine by the maintainer yet —
  please report any startup issue.

## 中文说明

补丁版：会话里的用户 id 被篡改或损坏时，不再把每个页面打成
500。`load_user` 新增守卫：`_user_id` 非数字（篡改的 Cookie、
别的部署的旧会话）按未登录处理，不再让 `int()` 在用户加载器里
抛 `ValueError`、导致不清 Cookie 就一直 500。新增
`tests/test_user_loader.py`。无功能与表结构变化。Windows exe
由 Actions 打包，尚未经真机运行验证。
