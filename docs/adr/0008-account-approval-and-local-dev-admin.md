# 0008 — New accounts need admin approval; a fixed admin exists only locally

- Status: accepted
- Date: 2026-10-26
- Rules: T1, T4 (`ARCHITECTURE.md` Part B), audit S3
- Implementation (checked 2026-10-30 on `develop` @ `48960b6`): **done** (`5f432f1`; `ensure_dev_admin` refuses to run outside `ENVIRONMENT=local`; covered by `tests/accounts/`). The missing approval notification is tracked in `docs/todos/BACKEND.md` › Auth and users.

## Context

Anyone who got past the servers' basic auth could self-register and was logged in at once, with any password. Developers also had no reliable way to get an admin account on a fresh local stack.

## Decision

1. Registration creates an **inactive** account and does not log in. An admin activates it with the "Active" switch in the admin panel (`user/update` with `update_type: admin`, `is_active: true`). Login tells a pending user "not approved" only when the password is correct.
2. Registration and password changes enforce `AUTH_PASSWORD_VALIDATORS`.
3. Accounts created by admins (`manage.py user_add [--role …]`) are active immediately.
4. The local stack gets a fixed admin from `.env` (`DEV_ADMIN_USERNAME`, `DEV_ADMIN_PASSWORD`). `manage.py ensure_dev_admin` creates or refreshes it at backend start, and **refuses to run unless `ENVIRONMENT=local`**. On the servers, developers get the admin role through `user_add --role admin` or from another admin.

## Consequences

- Someone has to approve new users. There is no notification yet, so admins need to look at the admin panel.
- Accounts that existed before this change stay active.
- The local admin password is public, in the tracked `.env`. That is acceptable only because the local stack listens on 127.0.0.1 (since `9153e8f`) and the command refuses to run on servers.
