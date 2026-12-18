# ReqManage v1.0.5

Patch release: the health check now reports database outages as
JSON 503 instead of an HTML 500 page. No feature or database
schema changes.

## Changes

- `GET /healthz` (used by the Docker `HEALTHCHECK` and reverse
  proxies) returns `503 {"status": "error"}` when the database
  probe fails, instead of falling through to the HTML 500 error
  page. Probes can decide on status code + `status` field alone.
  The response never echoes exception details, so connection
  strings and host names are not exposed to unauthenticated
  requests, and the failed session is rolled back.
- `/healthz` responses now carry `Cache-Control: no-store`, so a
  reverse proxy cannot cache a stale `ok` and mask an outage.
- New `tests/test_healthz.py` (healthy 200 + no-store; simulated
  database failure 503 JSON without leaked details).

## Notes

- The packaged Windows `.exe` is built by GitHub Actions; it has
  not been run on a real Windows machine by the maintainer yet —
  please report any startup issue.

## 中文说明

补丁版：健康检查在数据库不可用时返回 JSON 503，不再落到 HTML
500 错误页。`GET /healthz`（Docker HEALTHCHECK 与反向代理探活
用）探活失败时返回 `503 {"status": "error"}`，探活方只看状态
码与 status 字段即可判读；不回显异常细节，未登录请求拿不到
连接串/主机名，失败会话会回滚。响应加 `Cache-Control:
no-store`，防止反代缓存旧的 ok 结果掩盖故障。新增
`tests/test_healthz.py`。无功能与表结构变化。Windows exe 由
Actions 打包，尚未经真机运行验证。
