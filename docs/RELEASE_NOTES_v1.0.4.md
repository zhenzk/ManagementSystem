# ReqManage v1.0.4

Patch release: no more publicly known default session secret. No
feature or database schema changes.

## Changes

- `SECRET_KEY` no longer falls back to a hard-coded default string
  that anyone could read in the source and use to forge sessions.
  Resolution order: `REQ_MANAGE_SECRET_KEY` environment variable,
  then a random 32-byte key generated on first start and persisted
  to `.secret_key` next to the app (mode 0600 where supported,
  reused across restarts so logins survive), then — only if that
  file cannot be written — an ephemeral random key (sessions reset
  on restart, but never signed with a known default).
- `.secret_key` is git-ignored. Multi-instance deployments should
  still set `REQ_MANAGE_SECRET_KEY` explicitly so every instance
  shares one key.
- New `tests/test_secret_key.py` (env wins, generate+persist+reuse,
  unwritable path falls back to ephemeral random).

## Upgrade note

- If you relied on the old default (no env var set), existing
  sessions are invalidated once on upgrade — users simply log in
  again. Deployments that already set `REQ_MANAGE_SECRET_KEY` are
  unaffected.

## Notes

- The packaged Windows `.exe` is built by GitHub Actions; it has not
  been run on a real Windows machine by the maintainer yet — please
  report any startup issue.

## 中文说明

补丁版：会话密钥不再回退到源码里公开的硬编码默认值（任何人可据此
伪造会话）。解析顺序：环境变量 `REQ_MANAGE_SECRET_KEY` > 首次启动
自动生成并持久化到应用目录 `.secret_key`（0600 权限，重启复用、
登录不失效）> 文件不可写时用临时随机值（重启需重新登录，但绝不用
公开默认值）。`.secret_key` 已加入 .gitignore；多实例部署仍应统一
设置环境变量。原先未设环境变量的部署升级后已有会话失效一次，重新
登录即可；已设环境变量的不受影响。无功能与表结构变化。Windows
exe 由 Actions 打包，尚未经真机运行验证。
