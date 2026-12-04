# 0002 — One codebase, configuration from the environment

- Status: accepted; decision 3 amended by [0009](0009-tracked-dev-defaults-servers-fail-closed.md) (dev defaults stay tracked)
- Date: 2026-10-23
- Rules: T4, T5, T6, T14 (`ARCHITECTURE.md` Part B)
- Implementation (checked 2026-10-30 on `develop` @ `48960b6`): **partial.** 3 is replaced by 0009; 5 holds (`makemigrations --check` finds nothing). 1: the source on `develop` is unified, but `deploy-dev` still carries source changes of its own (`app.config.js`, `plugins/axios.js`, `VideoPlayer.vue`, `TabWindowHeatmap.vue`) and neither deploy branch has taken `develop`'s current source yet (`docs/todos/INFRA.md` › Server checklist). 2: 37 literal `"/predictions/"` paths remain. 4: containers start from a prebuilt venv (`uv run --no-sync`) and the server frontend uses `npm ci`; `danihodovic/celery-exporter:latest` and `nginx:alpine-slim` in `frontend/Dockerfile` still float.

## Context

`deploy-dev` carries hand-edited copies of `settings.py`, `sportvid/celery.py`, `utils/urls.py` and `utils/events.py`, while `develop` hard-codes DB credentials, the broker URL and `http://localhost` media URLs. `.env` and `config/backend.json` are tracked with dev defaults. Some images float (`:latest`, `nginx:alpine-slim`), and storage roots appear as literals (`"/predictions/"` 35 times).

## Decision

1. Deploy branches differ from `develop` only in compose, env and proxy files. Python and JS source is identical across branches.
2. Every host, URL, credential, broker URL, public base URL and storage root comes from env vars or the Django settings secret. Code reads them through `settings`.
3. No credentials or secret keys in tracked files. Dev defaults live in `*.example` files. Settings fail closed: no `SECRET_KEY` means no start, and `DEBUG` defaults to False.
4. Images are pinned to version tags. Containers start with frozen lockfiles (`uv run --frozen` or a prebuilt venv; `npm ci`).
5. Schema changes go only through migrations.

## Consequences

- `develop` must adopt the env-based settings that `deploy-dev` already uses, and add a `PUBLIC_BASE_URL`. *(Done in `3fd4c46`.)*
- ~~`.env` and `config/backend.json` get untracked. Developers copy them from `*.example`.~~ *(Reversed by [0009](0009-tracked-dev-defaults-servers-fail-closed.md).)*
- `.gitignore` must stop ignoring `*.yml`, `Dockerfile` and `tests/`, so new infra and test files are committed. *(Done: `tests/` in `7ddf703`, `*.yml`/`Dockerfile`/`README.md` in `32316d5`.)*
