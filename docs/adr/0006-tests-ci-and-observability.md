# 0006 — Tests, CI and observability

- Status: accepted
- Date: 2026-10-23
- Rules: T7, T17 (`ARCHITECTURE.md` Part B)
- Implementation (checked 2026-10-30 on `develop` @ `48960b6`): **partial.** 1: the auth matrix, accounts, settings, quotas, jobs and catalogue are covered and run in CI (`.github/workflows/tests.yml`); upload → HLS and the run lifecycle have tests in the working tree (not committed yet); result listing and export are missing. 3: only Valkey and Postgres have compose healthchecks. 4: `LOG_LEVEL` defaults to DEBUG and Ray logs request inputs at ERROR; backend log lines carry `video_id`/`plugin_run_id`/`job_id`/`task_id` through `backend/log_context.py` on `refactor/delete-cancel-logging` (`c3fa32b`), the analyser and Ray don't. 5: no error reporter, and the follow-up ADR choosing one is not written. Open work: `docs/todos/BACKEND.md` › Tests, `INFRA.md` › Health checks, Logging.

## Context

There are no tests: `tests.py` is a stub and there is no CI on `develop`. The backend compose healthcheck is commented out and points to a nonexistent `/api/readyz/`, although `/api/healthy` exists. No error reporter is configured. Successes are logged at ERROR, Ray logs every request's inputs at ERROR, and `LOG_LEVEL` defaults to DEBUG.

## Decision

1. pytest-django characterization tests cover the critical flows: the auth/authorization matrix, upload → HLS enqueue, the plugin run lifecycle (create, progress, cancel, delete), result listing and export. They run in CI on every PR to `develop`.
2. Refactors add characterization tests for the touched behaviour *before* changing it.
3. Each service exposes a health endpoint wired to a compose `healthcheck`.
4. Logs carry `plugin_run_id` / `job_id`. ERROR is reserved for errors, and the production default level is INFO.
5. Unhandled exceptions are sent to an error reporter. Which tool is still open; choose it in a follow-up ADR.

## Consequences

- `.gitignore` must stop ignoring `tests/` (see 0002). *(Done in `7ddf703`.)*
- CI needs a runner able to start Postgres and Valkey, or tests use SQLite plus fakes. Decide when setting up R0. *(Decided: SQLite plus fakes for Valkey and Celery, `tests/settings.py` and `tests/conftest.py`, on GitHub-hosted runners without the GPU stack.)*
