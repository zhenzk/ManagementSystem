# GitHub Setup Checklist

This file is a practical checklist for publishing and maintaining the repository on GitHub.

## 1. Repository settings

Recommended:

- Enable **Issues**
- Enable **Pull Requests**
- Enable **Actions**
- Enable **Security / Private vulnerability reporting** if available
- Enable **Discussions** only if you want community Q&A
- Set default branch to `main`

## 2. About section

Use the text from `docs/REPO_DESCRIPTION.md`.

Suggested topics:

```text
flask python requirements-management kanban sqlite postgresql self-hosted intranet dashboard reporting
```

## 3. Labels

Recommended labels:

### Type
- `bug`
- `enhancement`
- `documentation`
- `question`
- `security`

### Priority
- `priority: high`
- `priority: medium`
- `priority: low`

### Area
- `area: ui`
- `area: backend`
- `area: reports`
- `area: deployment`
- `area: permissions`
- `area: integrations`

### Status
- `good first issue`
- `help wanted`
- `needs reproduction`
- `wontfix`

## 4. Branch protection

Recommended for `main`:

- Require pull request before merging
- Require status checks to pass
- Require branches to be up to date before merging
- Include administrators only if you want strict protection

## 5. Releases

For the first release:

- Tag: `v1.0.0`
- Release title: `ReqManage v1.0.0`
- Release notes: use `docs/RELEASE_NOTES_v1.0.0.md`
- Optional asset: upload `dist/需求管理系统.exe` separately if you want a Windows no-install build

## 6. Social preview

Use `docs/assets/banner.svg` as the base for your GitHub social preview image.

## 7. Recommended pinned sections in README

Already included:

- Banner
- Badges
- Quick start
- Deployment guide
- Contributing
- Security
- Screenshots

## 8. Post-publish checks

After publishing, verify:

- README images render correctly
- Actions workflow starts on push
- Docker instructions work on a clean machine
- Default passwords are clearly marked as temporary
- `.env`, databases, uploads, backups, and local caches are ignored
