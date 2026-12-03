# Infrastructure TODOs

Docker, deployment, servers, CI, logging and monitoring, repo hygiene. Paths below are relative to the repo root. See [README.md](README.md) for the conventions.

## Server follow-ups

Both deploy branches took the refactored `develop` on 2026-11-06 (`0635f1f1`), so the old checklist is closed. Since then `deploy-dev` took `develop` @ `f3ff9d78` (2026-11-19, `121bb325`); `deploy-prod` is still at `0635f1f1` plus Henrik's server-only commits (restart policies 2026-11-16, nginx 1.30.7 2026-11-19; checked 2026-11-27).


Not verifiable from the repo:

- [ ] `docker-compose.dev.yml` and `docker-compose.prod.yml` publish Valkey on all interfaces (`${VALKEY_INTERNAL_PORT}:${VALKEY_INTERNAL_PORT}`, commented "open on purpose, for debugging from outside"). Either confirm that the host firewall blocks the port from outside, or bind it to `127.0.0.1` and debug through an SSH tunnel. It matters more now that the queue is persistent.
- [ ] Confirm that `recompute_storage_usage` was run after the 2026-11-06 deploy.
- [ ] **Ray's log files in `/tmp/ray` can grow without limit** (found 2026-11-17, not measured on the servers yet). Details below.

### Ray logs in the `inference_ray` container's `/tmp`

**Where.** `inference_ray` starts Ray with `ray start --head` and `serve run deploy.<env>.yml` and mounts nothing at `/tmp` (no tmpfs, no volume; [docker-compose.dev.yml:67](../../docker-compose.dev.yml#L67), same in prod). Ray keeps everything under `/tmp/ray/session_<timestamp>/`: the logs of the raylet, GCS, dashboard, Serve controller and proxy, one `.out`/`.err` pair per worker process, one log per Serve replica, and spilled objects. All of it lives in the container's writable layer, i.e. under `/var/lib/docker` on the server's root disk, not under `/mnt/data`. Disk checks of the data folders do not see it.

**Why it grows.** (Ray 2.42, from the installed package.)

- Each log file is rotated at 512 MB and keeps 5 backups, so a single file can take about 3 GB (`ray/_private/ray_constants.py:231` in the `inference_ray` image; the local `.venv` no longer has Ray).
- The number of files is not bounded. The Serve applications scale to zero (`min_replicas: 0`, [deploy.prod.yml:27](../../inference_ray/deploy.prod.yml#L27)), and every scale-up starts new worker processes with new log files. Ray never deletes the files of workers that have ended.
- Every start of Ray (a container restart without recreating the container, a crash with the restart policy) opens a new `session_<timestamp>` folder. Ray does not remove the old ones.
- The container is only recreated, and the layer cleared, when its image or its compose configuration changes. A deploy that only changes code under the bind mounts keeps the container and its `/tmp`.

Not affected: the backend, Celery and beat containers mount `/tmp` as tmpfs. Docker's own container logs (stdout) are capped in the server compose files (`json-file`, `max-size: 50m`, `max-file: 5`); the local `docker-compose.yml`/`.cuda.yml` set no cap. The analyser container has no tmpfs either, but writes nothing large to `/tmp`.

**Check first** (dev and prod):

```sh
docker exec inference_ray_<env> du -sh /tmp/ray
docker exec inference_ray_<env> sh -c 'ls /tmp/ray; ls /tmp/ray/session_latest/logs | wc -l'
docker ps -s --filter name=inference_ray   # SIZE = the writable layer
df -h /var/lib/docker
```

**Fix, once it is measured** (in all four compose files, so local setups behave the same):

1. Cap rotation for the inference_ray service: `RAY_ROTATION_MAX_BYTES` (e.g. 50 MB) and `RAY_ROTATION_BACKUP_COUNT` (e.g. 3). `ray start` passes them to its components and workers, and Serve replica logs use the same values. Some Serve components keep the 512 MB default.
2. Bound the number of files: give `/tmp/ray` its own volume and clear old sessions on start (e.g. `find /tmp/ray -maxdepth 1 -name 'session_2*' -mtime +7 -exec rm -rf {} +` before `ray start`). A tmpfs with a size limit would also do, but then spilled objects and logs take RAM, and a full tmpfs stops Ray.
3. Optional: a periodic job that removes worker logs of ended processes older than N days.

### When `develop` @ `549e9560` is deployed

Deployed on dev on 2026-11-19 (`121bb325`); the dev steps were done on 2026-11-27 (see Done). Open for prod, which is still at `0635f1f1` (checked 2026-11-27). With the prod deploy:

- [ ] Run `./manage.sh <env> migrate` right after the deploy (migration `0072`). Until then no plugin run can be created (`request_parameters` column).
- [ ] Plugin-run uploads now live in `${DATA_PATH}/backend_cache/plugin_uploads` (created by the backend as the app user).
- [ ] The Valkey container gets a bind mount `${DATA_PATH}/valkey` (created by Docker, owned by root; Valkey runs as root in the container, as before). `manage.sh <env> wipe` does not clear it.
- [ ] A new `celery-beat` container starts per environment. Check its first `media.orphans`, `predictions.orphans` and `uploads.orphans` log lines (03:30 UTC), or run `cleanup_orphans` by hand, before turning on `ORPHAN_CLEANUP_DELETE` (BACKEND.md › Scheduled cleanup).
- [ ] After the deploy every video is uploaded to the analyser once more under its content ID, and the result cache misses once per video and plugin (its keys contain the input IDs).
- [ ] The deploy branches' celery-exporter (server-only commits) may want `--task-events` on `celery-beat` too; not needed for the schedule itself.

### When `develop` @ `61b25426` is deployed

PR #50 (`7703ea39`, `a3a0c99c`, `1b038fa1`, `657cd360`, `bc2d72c0`, `1ff1d803`), merged into `develop` on 2026-12-03. Not deployed yet; open for dev and prod. No migration.

- [ ] Restart backend, `celery-io`, `celery-gpu`, `analyser` and `inference_ray` in the same deploy: the gRPC contract changed (`GetPluginStatusResponse.error_type`, `error_message`, `model_sha256`). The regenerated stubs need a Protobuf runtime ≥ 5.29.0 (the lock has 5.29.3).
- [ ] `docker-compose.dev.yml` and `docker-compose.prod.yml` now mount `${DATA_PATH}/models` read-only into the analyser. Check the mount survives the merge into the deploy branches (they carry server-only commits). Without it, model plugins still run but never use the result cache (analyser log: "model files not readable here, result cache not used").
- [ ] `object_tracker`, `osnet_reid` and `team_clustering` miss the result cache once per input after the deploy (the keys now include the model files' hashes).
- [ ] Dev: the ball checkpoint `yolox/yolox_l-sahi-sn-ball-native.pth` was replaced under the same name on 2026-11-27 while the cache keys ignored model content, so a ball result computed with the old weights can have been served from the cache since. This deploy ends that; rerun ball tracking where it matters.
- [ ] After the deploy: upload an `.MP4` file; run `object_tracker` twice (the second run comes from the cache, and its `provenance` shows `models` with hashes); run a plugin against a stopped Ray app (failure reason `analyser_plugin_not_deployed`).

### When `cleanup/plugins` is deployed

Merged into `develop` on 2026-11-19 and deployed on dev the same day; the dev steps were done on 2026-11-27 (see Done). Open for prod:

- [ ] The `inference_ray` image is rebuilt with 29 fewer packages, and its container is recreated (the compose files lost `NUMBA_CACHE_DIR`), which also empties its `/tmp/ray` once.
- [ ] Prod no longer deploys the `bytetrack` Ray application; old bytetrack runs stay readable. Optional, before: count the plugin runs per type (step 0 of [inference/plugin-cleanup.md](inference/plugin-cleanup.md)).

### When `feature/sahi-player-crossing-relink` is deployed

Committed as `7d33cb1b`, merged into `develop` on 2026-11-19 (`f3ff9d78`) and deployed on dev the same day; the dev steps were done on 2026-11-27 (see Done). Open for prod. The checkpoint file names below match the presets in `serializers/object_tracker.py` (checked 2026-11-27).

- [ ] Copy the new player checkpoint `yolox/yolox_l-sahi-sn-player.pth` into `<data>/models` on prod (as the app user, 1003:1003; done on dev), and replace `yolox/yolox_l-sahi-sn-ball-native.pth` with the newer ball checkpoint (same file name). Without the first, `yolox_sn_player_sahi` runs fail when they load the model. Once `develop` @ `61b25426` is deployed, the replaced ball checkpoint needs no version bump: the cache key includes its hash.
- [ ] Add both files to the model bundle that README.md step 2 downloads (not a server step; independent of the deploys). Since `8ca1d1ac` on `develop` (`228a128e` on `deploy-dev`, pushed) README step 2 lists all 19 checkpoints the presets load, and `config/models.sha256` their checksums from this workstation; check the bundle with `sha256sum -c` after rebuilding it.
- [ ] `object_tracker` is now version 0.5, so the result cache misses once per video. Ball results change for new runs (new defaults, decoy rule); older runs keep theirs.
- [ ] A stored request that set `gta_link.use_connect` or a removed ball tracker key fails validation on re-queue. Clients never sent them, so none should exist; check `request_parameters` if a re-queue fails.

## Deployment and CI/CD

- [ ] Run migrations automatically in the deploy pipeline when Django models change. `manage.sh <env> build` (the systemd start command) doesn't migrate; only `manage.sh <env> migrate` does. Each release with a migration (now `0072`) breaks the backend between the deploy and the manual migrate.
- [ ] Roll back automatically when deploying the current commit fails.
- [ ] Use Singularity/Apptainer instead of Docker for the inference server.

## Reproducible builds (T6)

- [ ] Pin the two floating base images: `danihodovic/celery-exporter:latest` (local compose files) and `nginx:alpine-slim` (`frontend/Dockerfile`, the local frontend). The proxy is pinned (`nginx:1.30.7-alpine-slim` on every branch). The app images tagged `:latest` are names for local builds, not pulls. (audit V8)

## Health checks and monitoring (T7)

- [ ] **Health checks for every Docker service.** On the servers only Valkey and the backend have one. Still missing: analyser, Ray, the Celery workers, `celery-beat` and the frontend; locally the backend healthcheck is commented out and points to a nonexistent `/api/readyz/` (use `/api/healthy/`, as the server files do). (audit V7 · [docker-compose.yml:326](../../docker-compose.yml#L326))
  - [ ] GPU availability health check.
- [ ] **Monitoring and alerting** for errors, services that are down, low storage and critical utilisation, e.g. [Prometheus](https://prometheus.io/docs/introduction/overview/). Metrics exist already (`django-prometheus` at `/api/metrics`, `celery-exporter` on 9808, Ray GPU metrics), and the deploy branches start Prometheus (server-only commits). Neither deploy branch has alert rules or an Alertmanager (checked 2026-10-30). The E2E test (`tests/e2e/`, `c1e00c88`) reads these metrics through the Prometheus API after a run, but only when started by hand; it does not alert.
  - [ ] Send an automatic email warning on errors during plugin execution or other backend problems.
- [ ] Choose and add an error reporter for unhandled exceptions (ADR 0006 leaves the tool open).

## Logging

- [ ] Check components and log levels to reduce overhead and workload. The server compose files default `LOG_LEVEL` to `INFO`; the local compose files default to `DEBUG` and the local `.env` sets `debug`.
  - [ ] Stop the inference server's logs from bloating; see the [Ray logging guide](https://docs.ray.io/en/latest/ray-observability/user-guides/configure-logging.html). The server deploy files set `log_level: WARNING` and turn off the access log (`32316d5`), and the ERROR-level request logging is gone; check the log volume again after the next deploy.
  - [ ] Automate cleanup of temp files and logs (logrotate for what Docker's log cap doesn't cover). Orphaned media files: BACKEND.md › Scheduled cleanup.

## Security on the servers

- [ ] Give the Ray dashboard (`ray.sportvid.dshs-koeln.de`, which allows job submission) its own credential or an IP allowlist instead of the shared `.htpasswd`. (audit report § 5.7)
- [ ] Check why this workstation accepted outside connections during the 2026-10-23..26 test run (port 8010 was probed from the internet): firewall, router forwarding. The local stack itself binds to `127.0.0.1` since `79c3b7d7`.

## Repo hygiene

- [ ] Remove unnecessary prints and debug logs in the analyser and Ray (6 `print()` calls left in `analyser/src` and `inference_ray/src` outside `third_party/`, counted 2026-11-27: 4 in `analyser/src/bin/export_on_success.py`, 1 in `analyser/src/analyser/server.py`, 1 in `inference_ray/src/inference_ray/plugin.py`; the plugin cleanup removed most of the 25 counted on 2026-11-13). The backend part is done.
- [ ] `django_celery_beat` is installed, but the new `celery-beat` service uses Celery's file scheduler with `CELERY_BEAT_SCHEDULE` from settings. Remove the app and its tables unless schedules should become editable in the admin. (audit D3)

## Done (delete after the next release note)

- [x] The proxy build files (`proxy/Dockerfile`, `proxy/nginx.conf`, `docker-compose.proxy.yml`) are identical on `develop`, `deploy-dev` and `deploy-prod` (checked 2026-11-27): nginx 1.30.7 (`3d4ef630` → `29582b45` on `develop`, `4b177128` on `deploy-dev`), restart policy and lazy Ray dashboard upstream from `4a0c4629` (`ceb9cf60` on `develop`, `73274162` on `deploy-dev`). Only `deploy-prod` builds the proxy (`manage.sh shared`). `docker-compose.db.yml` (same shared stack) still differs: `restart: unless-stopped` for Postgres is only on `deploy-prod` (`6aa4e52d`).
- [x] Dev deploy steps for `develop` @ `549e9560`, `cleanup/plugins` and `feature/sahi-player-crossing-relink` (deployed on dev on 2026-11-19, `121bb325`), done by hand on 2026-11-27: migration `0072`, plugin-upload folder and Valkey bind mount in place, first `celery-beat` orphan reports checked, `inference_ray` image rebuilt and its container recreated, SAHI player checkpoint copied and ball checkpoint replaced. The same steps for prod are open above.

Items with `8b856055` are on `develop` since 2026-11-17 and deployed on dev (2026-11-19), not on prod; `c1e00c88`/`1769725f` are on `develop` (the workflow runs on the self-hosted runner, no deploy needed). All other hashes are deployed on both servers with `0635f1f1` (2026-11-06).

- [x] End-to-end test against dev (Henrik): `tests/e2e/run_e2e.py` uploads a test video, runs `object_tracker` (and `team_clustering` in the `plugins` scenario) and checks the expected Prometheus signals for the run's time window; PASS/FAIL/INCONCLUSIVE as exit code. Manual `workflow_dispatch` only (`.github/workflows/e2e-dev.yml`, self-hosted runner on sportvid01, test videos in `/opt/e2e-data`), because it puts real GPU load on the host prod shares (`c1e00c88`, `dccbe7e5`, `1769725f`).
- [x] The server Valkey keeps the Celery queue in `${DATA_PATH}/valkey` (`--appendonly yes`), so QUEUED runs survive `manage.sh … down` (`8b856055`; checked with a recreated container).
- [x] `celery-beat` service in all four compose files for the scheduled cleanup (`8b856055`).

- [x] The backend has a compose healthcheck on the servers: `GET /api/healthy/` every 30 s in `docker-compose.{dev,prod}.yml` (`32316d5`).
- [x] Backend debug output: `print()` calls replaced by `logger.debug` (`274bdf5`, BACKEND.md).
- [x] U1 the server compose files (`docker-compose.{dev,prod,db,proxy}.yml`), `manage.sh` and the deploy workflows are tracked on `develop`; a push to `deploy-dev`/`deploy-prod` deploys through `.github/workflows/deploy-{dev,prod}.yml` (`32316d5`).
- [x] The server compose files run `manage.py reconcile_plugin_runs` before gunicorn and don't run `ensure_dev_admin` (`32316d5`).
- [x] V8 images install with `uv sync --frozen` at build time and containers start with `uv run --no-sync`, so nothing resolves at startup; the server frontend builds with `npm ci` (`32316d5`).
- [x] D5 `.gitignore` no longer ignores `*.yml`, `Dockerfile` or `README.md` (`32316d5`).
- [x] Docker log size is capped on the servers (`max-size: 50m`, `max-file: 5` for every service in `docker-compose.{dev,prod}.yml`), and their `LOG_LEVEL` defaults to INFO (`32316d5`).
- [x] D4 the stale `build/lib` copies are gone (untracked; none found on 2026-10-30).
- [x] D3 removed the `CELERY_TASK_ROUTES` entry that matched no task and the first of two identical `IMAGE_RESOLUTIONS` (`274bdf5`, 2026-10-30).

- [x] 🔴 B5 source files are unified across branches (settings, celery, events, media URLs, `app.config.js`) (`d8cafef8`); merging into `deploy-dev` is in the server checklist above.
- [x] T17 CI: `.github/workflows/tests.yml` runs the pytest suite on GitHub-hosted runners for pushes and PRs to `develop` and `refactoring`, without the GPU stack (`ce267e95`).
- [x] Local stack: all published ports bound to `127.0.0.1` (`79c3b7d7`). Before, the GPU compose file exposed backend, frontend and an unauthenticated Valkey on all interfaces.
- [x] `.env` and `config/backend.json` stay tracked with dev defaults; the servers fail closed instead (decided 2026-10-26, ADR 0009).
- [x] TODO comments in the code collected into `docs/todos/` (2026-10-23).
