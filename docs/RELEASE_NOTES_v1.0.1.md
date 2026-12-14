# ReqManage v1.0.1

Patch release: webhook SSRF hardening and hermetic tests. No user-facing
feature changes; the webhook channel remains disabled by default.

## Changes

- Webhook SSRF guard now also rejects non-globally-routable targets
  (CGNAT 100.64/10, benchmarking/documentation ranges) via `ip.is_global`,
  on top of the existing private/loopback/link-local/reserved checks.
  WeCom and DingTalk robot endpoints are public addresses and unaffected.
- Webhook tests no longer depend on real DNS or send real HTTP requests:
  DNS resolution and `urlopen` are mocked, and new tests cover literal
  private/metadata/CGNAT targets and mixed public+private DNS answers.
  This fixes a false failure on machines whose DNS resolves public names
  to non-global addresses.
- Release workflow now reads `docs/RELEASE_NOTES_<tag>.md` instead of a
  hard-coded v1.0.0 file, so future tags publish their own notes.

## Notes

- The packaged Windows `.exe` is built by GitHub Actions on tag push;
  it has not been run on a real Windows machine by the maintainer yet —
  please report any startup issue.

## 中文说明

补丁版：webhook SSRF 防护补齐 CGNAT 等非全球地址段；webhook 测试改为
mock DNS 与 HTTP，不再依赖真实网络（修复内网/沙箱 DNS 下的误报失败）；
Release 工作流按 tag 读取对应发布说明，不再写死 v1.0.0。webhook 仍
默认关闭，无用户可见功能变化。Windows exe 由 Actions 打包，尚未经真机
运行验证，有启动问题请提 issue。
