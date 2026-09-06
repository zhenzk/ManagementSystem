# ReqManage v1.0.0

First public open-source release.

## Highlights

- Full requirement lifecycle: submit → review → claim → breakdown → track → report → audit
- Role-based access with factory/project visibility rules
- Kanban boards, reports, factory reports, and BI dashboard
- Comments, attachments, notifications, overdue reminders
- CSRF protection and authenticated attachment downloads
- Docker Compose deployment and GitHub Actions CI
- English + Chinese README with real screenshots

## Included in this release

- Source code
- Docker deployment files
- CI workflow
- Deployment guide
- Issue / PR templates
- Security policy

## Recommended post-release steps

- Change default passwords after first deployment
- Set a strong `REQ_MANAGE_SECRET_KEY`
- Prefer PostgreSQL for multi-user teams
- Upload the packaged Windows `.exe` separately as a Release asset if needed

## Notes

This release is optimized for small teams and intranet deployments. It is not a multi-tenant SaaS platform.
