# Local stack

Use it when setting up SportVid on your machine, starting or stopping the stack, logging in, running the frontend dev server, or looking up local configuration.

## Rules

- Pick **one** stack (CPU or GPU) and use it for every command. Set `COMPOSE_FILE=docker-compose.cuda.yml` for the GPU stack; leave it unset for the CPU stack. Both have the same service names.
- All local ports listen on `127.0.0.1` only. Keep it that way in the compose files.
- `.env` and `config/backend.json` hold **dev defaults only**. Never put real credentials in them (T4, ADR 0009).
- Never run a bare `uv sync` at the repo root: the root project only needs four packages, and `uv sync` removes everything else from `.venv`, including the workspace packages and pytest. Use the commands below.

## Prerequisites

- Docker with the Compose plugin; for the GPU stack an NVIDIA GPU and the NVIDIA Container Toolkit.
- [uv](https://docs.astral.sh/uv/) (Python 3.10 from `.python-version`).
- About 20 GB of disk for images, models and data.

Prefix `docker` with `sudo` if your user isn't in the `docker` group.

## First start

```sh
git clone git@github.com:SportVid/sportvid.git && cd sportvid
git switch develop

# data folders and model weights: README.md step 2 (mkdir, model bundle, chown 1000:1000);
# check the weights with model-checkpoints.md

uv sync --all-packages                      # editor/tooling venv with every workspace member
export COMPOSE_FILE=docker-compose.cuda.yml # GPU stack; omit for CPU

docker compose up --build -d
docker compose exec backend python3 backend/src/backend/manage.py migrate
docker compose restart backend              # first start only: creates the local admin (needs the migrated DB)
```

## Logging in

- The backend creates an admin at every start from `.env`: `admin` / `sportvid-dev-admin` (`DEV_ADMIN_USERNAME`/`DEV_ADMIN_PASSWORD`). Only with `ENVIRONMENT=local`; `ensure_dev_admin` refuses on the servers (ADR 0008).
- Accounts from the registration dialog start **inactive**; activate them in the admin panel (`/api/admin/`).
- An active account with a role: `docker compose exec -it backend python3 backend/src/backend/manage.py user_add --role researcher`.

## Frontend

```sh
docker compose exec frontend npm ci
docker compose exec frontend npm run serve   # hot reload on http://localhost:8080
```

The app calls `/api` and `/thumbnails` same-origin everywhere (`frontend/app.config.js`); the dev server proxies them (`frontend/vue.config.js`), nginx does it on port 80 and on the servers. `npm run build` makes the bundle nginx serves on port 80. Video playback needs H.264/AAC (Firefox, Chrome); VS Code's built-in browser can't play the videos.

## Configuration

| What | Where | Notes |
|---|---|---|
| Ports, DB credentials, `DATA_PATH`, `ENVIRONMENT`, `VALKEY_PASSWD`, `DEV_ADMIN_*`, `PLUGIN_RUN_TIMEOUT` | `.env` (tracked) | `ENVIRONMENT=local` allows the dev defaults; anything else makes the backend refuse insecure settings. |
| Django settings overrides | `config/backend.json` → Docker secret `/run/secrets/django_settings` | Mapped by `config_lut` in `sportvid/settings.py` ([add-setting.md](add-setting.md)). |
| Analyser | `analyser/config.yml` | Cache and Ray address. |
| Ray Serve applications | `inference_ray/deploy.yml` (CPU), `deploy.cuda.yml` (GPU) | Servers use `deploy.dev.yml`/`deploy.prod.yml`. |
| Frontend API location | `frontend/app.config.js`, dev proxy in `vue.config.js` | Same on every branch. |

On the servers these values come from `/opt/deploy/.env.{dev,prod,db}` and the server's settings secret ([branches-and-deploy.md](branches-and-deploy.md)).

## Done when

`docker compose ps` shows every service up, `http://localhost:8080` (or `:80`) loads, you can log in as `admin`, and the Ray dashboard (`http://127.0.0.1:8265`, *Serve*) shows every application `RUNNING`.

## Related

[restart-after-change.md](restart-after-change.md), [debugging.md](debugging.md), [codebase-map.md](codebase-map.md).
