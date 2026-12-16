# ReqManage v1.0.3

Patch release: security response headers. No user-facing feature
changes and no database schema changes.

## Changes

- Every response now carries a baseline set of security headers:
  `X-Content-Type-Options: nosniff`, `X-Frame-Options: SAMEORIGIN`,
  `Referrer-Policy: same-origin`, and
  `Permissions-Policy: camera=(), microphone=(), geolocation=()`.
  Headers a view or reverse proxy already set explicitly are kept
  (`setdefault`, never overwritten).
- Deliberately not added: CSP (templates still use inline script/style;
  a strict policy needs a page-by-page pass first) and HSTS (intranet
  HTTP deployments are common; forcing HTTPS upgrades would break them).
- New `tests/test_security_headers.py` (3 tests: login + health check,
  404, explicit header not overridden). Full suite: 126 passed.
  Real-server smoke: `/login` 200 with all four headers, `/healthz` ok.

## Notes

- The packaged Windows `.exe` is built by GitHub Actions; it has not
  been run on a real Windows machine by the maintainer yet — please
  report any startup issue.

## 中文说明

补丁版：所有响应统一加安全头基线（nosniff / SAMEORIGIN /
Referrer-Policy / Permissions-Policy），视图或反代已显式设置的同名头
不覆盖。不加 CSP（模板仍有内联脚本/样式，需逐页梳理后再上）与 HSTS
（内网 HTTP 部署常见，强加会连不上）。新增 3 项测试，全量 126 passed；
真实起服务冒烟 /login 200 且四项头齐全、/healthz 正常。无功能与
表结构变化。Windows exe 由 Actions 打包，尚未经真机运行验证。
