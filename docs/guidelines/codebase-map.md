# Codebase map

Use it when you need to know what a folder, service or file is for. For how the parts talk to each other, see [ARCHITECTURE.md](../../ARCHITECTURE.md).

## Request and processing flow in one paragraph

The Vue app calls the Django API at `/api` (same origin). Django answers from Postgres and enqueues slow work as Celery tasks (Valkey is the broker). A plugin run is a Celery task that talks to the **analyser** over gRPC; the analyser caches results and forwards each step over HTTP to a **Ray Serve** application, which runs the model. Results come back as typed data objects (`packages/data`), and the task stores them as `PluginRunResult`/`Timeline` rows. Live updates reach the browser through one SSE stream fed by Valkey pub/sub.

## Repository root

| Path | What it is |
|---|---|
| `pyproject.toml`, `uv.lock` | Root of the **uv workspace** (members `packages/*`, `analyser`, `backend`, `inference_ray`; Python 3.10). `uv.lock` pins every Python dependency. |
| `Dockerfile` | Image for `backend`, `celery-io`, `celery-gpu`, `celery-beat` and `analyser` (python:3.10-slim, ffmpeg, uv). Installs with `uv sync --frozen`; source is bind-mounted, not baked in. `inference_ray/Dockerfile` (PyTorch/CUDA) and `frontend/Dockerfile` (nginx) build the other images. |
| `docker-compose.yml`, `docker-compose.cuda.yml` | Local stacks, CPU and GPU, with the same service names. |
| `docker-compose.{dev,prod,db,proxy}.yml`, `manage.sh` | Server stacks, driven by `manage.sh` from the deploy branches ([branches-and-deploy.md](branches-and-deploy.md)). |
| `.env`, `config/backend.json` | Local compose variables and Django settings overrides, dev defaults only ([add-setting.md](add-setting.md)). |
| `config/models.sha256` | Checksums of the model files the presets load ([model-checkpoints.md](model-checkpoints.md)). |
| `data/` (not in git) | Persistent local data, mounted into the containers (table below). |
| `tests/` | pytest-django suite, run in CI; `tests/e2e/` is the manual end-to-end test against dev ([backend-tests.md](backend-tests.md)). |
| `docs/` | `guidelines/` (this), `todos/` (open work), `adr/` (decisions). `ARCHITECTURE.md` is at the root. |

### Local services

| Service | Purpose | Port |
|---|---|---|
| `backend` | Django via gunicorn (`gthread` workers, `SCRIPT_NAME=/api`) | `127.0.0.1:8010` |
| `celery-io`, `celery-gpu` | Workers for the `io` (default, all plugin runs) and `gpu` (HLS conversion) queues | – |
| `celery-beat` | Scheduler for `CELERY_BEAT_SCHEDULE` (daily orphan cleanup) | – |
| `analyser` | gRPC server between backend and Ray | 50051 (internal) |
| `inference_ray` | Ray Serve, runs the plugins | 8010 internal HTTP; dashboard `127.0.0.1:8265` |
| `postgres`, `valkey`, `memcached` | Database; broker + pub/sub + progress + analyser result cache; Django cache | internal |
| `frontend` | nginx with the built bundle, proxies `/api`; also hosts `npm run serve` | 80, 8080 |
| `celery-exporter` | Prometheus metrics for Celery | `127.0.0.1:9808` |

### `data/` mounts

| Folder | In the containers | Contents |
|---|---|---|
| `data/media` | `/media` | Uploads and HLS assets, served by nginx at `/media` |
| `data/predictions` | `/predictions` | Plugin results on the backend side (`DataManager`); thumbnails at `/thumbnails` |
| `data/analyser` | `/data` | Plugin inputs and outputs on the analyser/Ray side |
| `data/models` | `/models` | Model weights |
| `data/backend_cache` | `/cache` | Result JSON cache; `plugin_uploads/` for files uploaded with a plugin run |
| `data/shared/db` | Postgres data dir | Database files |

## `backend/` — Django API and Celery

`backend/src/backend/` is the working directory of `manage.py`. One Django project (`sportvid/`) and one app (`backend/`).

| Path | What it is |
|---|---|
| `sportvid/settings.py` | All settings for every environment (`ENVIRONMENT` = local/dev/prod), Celery queues and beat schedule, `config_lut` for overrides. |
| `sportvid/urls.py`, `celery.py`, `wsgi.py` | Root URLconf (`admin/`, `healthy/`, `metrics`), Celery app, gunicorn entry. |
| `backend/urls.py` | Every API route, `<resource>/<verb>`. |
| `backend/views/` | One module per resource; every view subclasses `ApiView` ([api-endpoint.md](api-endpoint.md)). |
| `backend/utils/api.py` | `ApiView`/`api_function`: login check, JSON body, error status codes. |
| `backend/permissions.py` | `readable()`/`writable()` querysets per role, `OWNER_PATHS`, `PARAMETER_REFERENCES` (ADR 0001). |
| `backend/models.py` | Data model: `SportVidUser`, `Video`, `TrackingData`, `PluginRun`, `PluginRunResult`, `Timeline`, `TimelineSegment`, annotations, clusters, `CalibrationAssets`/`Calibration`, `LensProfile`, … |
| `backend/plugin_manager.py` | Plugin registry (`export_plugin`, `export_serializer`), parameter validation, the Celery task `run_plugin`. |
| `backend/plugin_catalogue.py` | Which plugins can run now (all their Ray plugins deployed). |
| `backend/plugin_runs.py` | Reconciliation and one-time re-queue of interrupted runs. |
| `backend/plugin_uploads.py` | Files uploaded with a plugin run (`uploaded_file_path()`). |
| `backend/cleanup.py` | Scheduled orphan cleanup of media, results and uploads. |
| `backend/serializers/` | DRF serializers that validate plugin parameters; model presets (`DETECTOR_DEFAULTS`, `REID_PRESETS`). |
| `backend/tasks/` | One backend task per plugin, plus `convert_video.py` (HLS conversion, watchdog, cleanup task). |
| `backend/signals.py`, `backend/utils/events.py` | Live updates (SSE) and the cancellation channel ([live-events.md](live-events.md)). |
| `backend/utils/analyser_client.py`, `utils/task.py` | gRPC client with progress mapping; `Task` base class with `run_analyser()`. |
| `backend/log_context.py`, `backend/middleware.py` | Correlation IDs and request IDs on log lines ([logging.md](logging.md)). |
| `backend/management/commands/` | `manage.py` commands ([management-command.md](management-command.md)). |
| `backend/migrations/` | `0001`–`0046` squashed; latest is `0072` ([django-migration.md](django-migration.md)). |

## `analyser/` — gRPC server

- `src/analyser/server.py`: stores uploads under `/data` (once per content ID), checks the **result cache** (key = plugin, inputs, parameters, plugin `version`), forwards to Ray over HTTP, reports progress, handles aborts.
- It imports the plugin classes from `inference_ray` to learn `requires`/`provides`/`version`, so it must restart after such changes.
- `config.yml`: data dir, cache, Ray address. `src/bin/`: CLI helpers.

## `inference_ray/` — Ray Serve

- One Ray Serve **application per plugin**, defined in four deploy files: `deploy.yml` (local CPU), `deploy.cuda.yml` (local GPU), `deploy.dev.yml` and `deploy.prod.yml` (servers). Tests keep them consistent ([ray-plugin.md](ray-plugin.md)).
- `src/inference_ray/main.py` (`app_builder`), `plugin.py` (`AnalyserPlugin`, `AnalyserPluginManager`, progress callback).
- `src/inference_ray/plugins/`: one module per plugin (top-level files are auto-imported); `detector/`, `tracker/`, `reid/` hold shared model code.
- `third_party/`: vendored code (ByteTrack, GTA-Link, sportsreid). Treat it as external.

## `packages/` — shared libraries

- `packages/data`: `DataManager` stores typed data objects by ID (zip of YAML metadata + payloads); types in `src/data/plugins/*_data.py` ([plugin-data-type.md](plugin-data-type.md)).
- `packages/interface`: `proto/analyser.proto` (edit this) and the generated `analyser_pb2*.py` (never edit by hand).
- `packages/utils`: video decoding/conversion, result cache (`cache/`), `model_paths.checked_model_path`, progress channel.

## `frontend/` — Vue 3 app

- Vue 3, Vuetify 3, Pinia, vue-i18n (en/de), PixiJS/paper.js/d3/Plotly, hls.js.
- `src/stores/`: one Pinia store per API resource; **all** HTTP goes through stores and `src/plugins/axios.js` (T19).
- `src/composables/usePluginParams.js` + `components/app/app-bar/ModalPluginRun.vue`: plugin forms. `ModalPlugin.vue` (batch dialog) is being retired.
- `src/locales/en.json`, `de.json`: every key in both.
- Since 2026-11-17 the frontend is changed only for trivial edits; larger frontend needs go to [docs/todos/FRONTEND.md](../todos/FRONTEND.md).
- No tests and no linter yet.

## Related

[local-stack.md](local-stack.md), [restart-after-change.md](restart-after-change.md), [add-plugin.md](add-plugin.md).
