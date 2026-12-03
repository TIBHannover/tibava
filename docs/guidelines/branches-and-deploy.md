# Branches and deployment

Use it when creating a branch, opening a PR, deploying to dev or prod, or running `manage.sh` on a server.

## Branches

```
develop ──┬── feature/<topic> ── PR ──► develop ──merge──► deploy-dev  ──► dev server
          └── fix/<topic>                       └──merge──► deploy-prod ──► prod server (+ shared proxy, Postgres)
```

- Branch from an up-to-date `develop`: `git switch develop && git pull && git switch -c feature/<topic>` (or `fix/<topic>`).
- Small commits with short imperative messages ("Add …", "Fix …"). PR into `develop` with the [pr-checklist.md](pr-checklist.md) done.
- CI (`.github/workflows/tests.yml`) runs the test suite on pushes to `develop`, `refactoring`, `refactor/**` and on PRs into `develop`/`refactoring`.

## Deploy branches

- `deploy-dev` and `deploy-prod` = `develop` merged in + **server-only commits** (compose files, proxy, server dependencies). Application code must be exactly what came from `develop`: both deploy workflows fail if their branch changes `backend/src`, `analyser/src`, `inference_ray/src`, `packages/*/src` or `frontend/src` compared with its merge base.
- A change that both branches need (e.g. a proxy base image) belongs on `develop` as well, so the branches don't drift.
- **Pushing a deploy branch deploys it.** `.github/workflows/deploy-{dev,prod}.yml` runs on the server's self-hosted runner and restarts the systemd unit `sportvid_{dev,prod}`, which runs `manage.sh <env> build`. That restarts the stack, so running plugin runs are interrupted (re-queued once, see `backend/plugin_runs.py`).
- Migrations do **not** run on deploy. Run `./manage.sh <env> migrate` right after a deploy that adds one; until then the backend may fail on new columns.
- Record the server steps a deploy needs (new folders, checkpoints, env values) in [docs/todos/INFRA.md](../todos/INFRA.md) under "When … is deployed" before you merge.

## `manage.sh` on the servers

`./manage.sh <prod|dev|shared> <command> [service…]`. Commands: `build`, `rebuild`, `up`, `down`, `stop`, `restart`, `logs`, `shell <service>`, `migrate`, `frontend-build`, `frontend-rebuild`, `complete-rebuild`, `clean-build-artifacts`, `wipe`.

- Each environment has its own working copy on its own branch: `/git/sportvid-dev` on `deploy-dev`; `/git/sportvid` on `deploy-prod` for `prod` **and** `shared`. `manage.sh` refuses to run on the wrong branch (override: `SPORTVID_SWITCH_BRANCH=1`).
- **Every command runs `git checkout -f`, `git fetch` and `git reset --hard origin/<branch>` first.** Never leave uncommitted changes in a server working copy, and never expect a local edit there to survive.
- `shared` (nginx proxy + Postgres for both environments) always builds from `deploy-prod`. A proxy change takes effect only through `deploy-prod` and `./manage.sh shared …`.
- Environment values come from `/opt/deploy/.env.{dev,prod,db}`; data lives under the `DATA_PATH` set there, not in `./data`.
- Server database: `./manage.sh shared shell postgres`, then `psql -U postgres`. ⚠️ Destructive SQL affects real users' data; not without a `pg_dump` backup and agreement from the maintainers.

## Done when

The deploy workflow run is green, `./manage.sh <env> logs backend` shows a clean start, pending migrations are applied, and the deploy steps in INFRA.md are ticked for that environment.

## Related

[pr-checklist.md](pr-checklist.md), [django-migration.md](django-migration.md), [model-checkpoints.md](model-checkpoints.md).
