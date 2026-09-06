# Security Policy

## Supported Versions

Security fixes are provided for the latest `main` branch and the latest published release.

## Reporting a Vulnerability

Please do **not** open a public issue for security-sensitive reports.

If you discover a vulnerability, report it privately to the project maintainer through the contact method listed on the GitHub repository profile, or open a private security advisory if the repository has GitHub Security Advisories enabled.

Please include:

- Affected version / commit
- Deployment mode (source, Docker, exe)
- Database backend (SQLite or PostgreSQL)
- Reproduction steps
- Impact assessment
- Any proof-of-concept payload, screenshots, or logs

## Security Scope

The project currently includes:

- CSRF protection for state-changing requests
- Authenticated attachment downloads (uploads are stored outside `static/`)
- Login failure lockout
- Forced password reset for seeded accounts
- Login IP and operation audit logs

The following are deployment responsibilities:

- Set a strong `REQ_MANAGE_SECRET_KEY`
- Change default seeded passwords after first login
- Run behind HTTPS in untrusted networks
- Restrict database access to trusted hosts
- Back up `data.db` / PostgreSQL data and the `uploads/` directory

## Known Non-goals

ReqManage is designed for small teams and intranet deployments. It is not a multi-tenant SaaS platform and does not currently include SSO/LDAP, fine-grained RBAC, or third-party identity provider integration out of the box.
