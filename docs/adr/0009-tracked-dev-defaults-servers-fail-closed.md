# 0009 — Dev defaults stay tracked; the servers fail closed

- Status: accepted
- Date: 2026-10-26
- Amends: [0002](0002-one-codebase-config-from-environment.md) (decision 3 and the consequence about untracking `.env` and `config/backend.json`)
- Rules: T4 (`ARCHITECTURE.md` Part B), audit S1/S2
- Implementation (checked 2026-10-30 on `develop` @ `48960b6`): **done** (`3fd4c46`; fail-closed checks covered by `tests/config/test_settings_servers.py`).

## Context

ADR 0002 planned to untrack `.env` and `config/backend.json` and let developers copy them from `*.example` files. That protects against real credentials ending up in git, but it also breaks `docker compose up` on a fresh clone and adds a manual step that the servers don't need: they read their configuration from `/opt/deploy/.env.*` and their own settings secret anyway.

Since `3fd4c46` the settings fail closed outside `ENVIRONMENT=local`. An unset `ENVIRONMENT` counts as a server, and the backend refuses to start with a placeholder or short `secret_key`, `debug: true`, missing DB or Valkey credentials or a non-https `public_base_url`. A broken settings secret stops startup everywhere.

## Decision

1. `.env` and `config/backend.json` stay tracked. They hold **dev-only** defaults for the local stack: `ENVIRONMENT=local`, the local DB login, an empty `VALKEY_PASSWD`, the local admin (ADR 0008) and a placeholder `secret_key`.
2. Real credentials never go into tracked files. Servers get them from `/opt/deploy/.env.{dev,prod}` and their settings secret.
3. The fail-closed checks in `settings.py` are what keeps the dev defaults off the servers. Weakening them needs a new ADR.

## Consequences

- T4's sentence "Committing dev-only defaults is allowed only in a clearly named `*.example` file" no longer applies to `.env` and `config/backend.json`.
- The local stack's passwords are public. That is acceptable only because the local stack listens on 127.0.0.1 (since `9153e8f`) and the dev-only commands (`ensure_dev_admin`) refuse to run outside `ENVIRONMENT=local`.
- The `.gitignore` consequence of ADR 0002 is unchanged. `tests/` and the CI workflows are tracked since `7ddf703`/`cd96157`; `*.yml`, `Dockerfile` and `README.md` since `32316d5`.
