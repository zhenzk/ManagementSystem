# ReqManage v1.0.6

Patch release: HTTPS deployments can now mark session cookies
`Secure` via environment variable. No feature or database schema
changes.

## Changes

- New `REQ_MANAGE_COOKIE_SECURE` switch (default `0`): set it to
  `1` when the app is served over HTTPS (directly or behind an
  HTTPS reverse proxy) and both the session cookie and the
  remember-me cookie carry the `Secure` attribute, so browsers
  never send them over plain HTTP. The default stays off because
  forcing `Secure` on an intranet HTTP deployment would make
  browsers withhold the cookie and break login entirely.
  Unrecognized values fall back to the default instead of silently
  changing the security baseline; an explicitly passed config
  value still wins over the environment.
- Remember-me cookie baseline aligned with the session cookie
  (`HttpOnly` + `SameSite=Lax`).
- English README corrected: `REQ_MANAGE_SECRET_KEY` no longer
  defaults to a dev value (since v1.0.4 it is auto-generated into
  `.secret_key`); both READMEs and `.env.example` document the new
  switch.
- New `tests/test_cookie_secure.py` (flag parsing, default off,
  env-on sets a real `Secure; HttpOnly` `Set-Cookie`, explicit
  config precedence).

## Notes

- The packaged Windows `.exe` is built by GitHub Actions; it has
  not been run on a real Windows machine by the maintainer yet —
  please report any startup issue.

## 中文说明

补丁版：HTTPS 部署可通过环境变量给会话 Cookie 加 `Secure`。
新增 `REQ_MANAGE_COOKIE_SECURE` 开关（默认 `0`）：经 HTTPS
（直连或 HTTPS 反代）对外时设为 `1`，会话与记住我 Cookie
都带 `Secure`，浏览器不会经明文 HTTP 发送；默认关是因为内网
HTTP 强制 Secure 会让浏览器不回送 Cookie、登录直接失效。
无法识别的值回退默认，显式 config 传入值优先于环境变量。
记住我 Cookie 基线与会话对齐（`HttpOnly` + `SameSite=Lax`）。
英文 README 修正 SECRET_KEY 默认值过时说明（v1.0.4 起首次
启动自动生成存入 `.secret_key`），双语 README 与
`.env.example` 同步新开关。新增 `tests/test_cookie_secure.py`。
无功能与表结构变化。Windows exe 由 Actions 打包，尚未经
真机运行验证。
