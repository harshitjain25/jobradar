# Security

## Reporting a problem
Please do not open a public issue for a security problem. Use GitHub's private
"Report a vulnerability" button on the repository's Security tab.

## What JobRadar handles
- **Your resume, profile and applications** stay in your own Postgres database.
- **Sent to the Claude API:** job posting text, and your resume text when it is parsed and when
  a tailored package is written or checked. Nothing else.
- **The API has no login when run locally.** It listens on localhost, rejects writes that come
  from other websites (Origin check), and should not be exposed to a network. A deployed copy
  must set `JOBRADAR_API_TOKEN` and restrict who can reach it (see `infra/terraform/`).
- **The browser extension** talks only to `localhost`, requests access to three job-board
  sites and `storage`, and never submits a form.
- **Secrets** belong in `.env` (git-ignored) or AWS Secrets Manager. A pre-commit hook blocks
  private keys.
