# Backend TODOs

Django API, Celery tasks, auth and the data model (`backend/src/backend/`). Paths below are relative to the repo root. See [README.md](README.md) for the conventions.

## Decoupling of query logic into services

- [ ] For all components under `backend/src/backend/backend/views/*.py`, mirror them into an equivalent `backend/src/backend/backend/services/*.py`
      and decouple the business logic (DB calls, queries, filters, etc.) from the HTTP requests.

## Reduce boilerplate code and redundnacy for tasks

- [ ] For all components under `backend/src/backend/backend/tasks/*.py` reduce redunancy and use super classes and inheritance where possible,
      keep the separate task classes slim and readable, they should only contain the custom logic.

## Auth and users

- [ ] Implement a 2FA solution (auth0).
- [ ] Email verification on registration. (code · `user.py` → [backend/videos-and-files.md](../components/backend/videos-and-files.md))
- [ ] Register the models in Django admin (`admin.py` is empty). (code · `admin.py` → [backend/videos-and-files.md](../components/backend/videos-and-files.md))
- [ ] Nobody is notified about accounts waiting for approval; admins have to check the admin panel (ADR 0008).

## API conventions and request handling (ADR 0005)

- [ ] Validate the `name`/`color` dicts when annotating segments. (code · `timeline_segment.py` → [backend/videos-and-files.md](../components/backend/videos-and-files.md))
- [ ] List endpoints that can grow have no `limit`/`offset` yet (T13, ADR 0005 decision 2).

## Exports

- [ ] Move `video/export` into an `io` Celery task that notifies through SSE (T9). Capture golden files of the current CSV/zip/ELAN output first. (audit V2 · [video_export.py:701](../../backend/src/backend/backend/views/video_export.py#L699))
- [ ] Let the user choose which timelines go into a CSV export. (code · `video_export.py` → [backend/videos-and-files.md](../components/backend/videos-and-files.md))
- [ ] ELAN export: timelines with duplicate names are silently skipped. Make the tier names unique instead. (code · `video_export.py` → [backend/videos-and-files.md](../components/backend/videos-and-files.md))
- [ ] ELAN export: find out why zero-length segments (`start == end`) occur. (code · `video_export.py` → [backend/videos-and-files.md](../components/backend/videos-and-files.md))

## Plugin runs and Celery jobs

- [ ] **`plugin/run/restart` for UNKNOWN runs (API only).** Step 3 of [backend/plugin-run-requeue.md](backend/plugin-run-requeue.md); steps 1, 2 and 4 are done (see below). Add the endpoint on top of `_plan_requeue`/`_requeue` in [plugin_runs.py](../../backend/src/backend/backend/plugin_runs.py), without the attempt limit and the time window, same write permission as `plugin/run/delete`; runs with uploaded files answer `restart_needs_uploads`. The button and the reason texts are frontend work, see FRONTEND.md › Plugin runs. Updated 2026-11-17.
- [ ] **Videos stuck in PROCESSING after a gpu-worker restart.** Nothing reconciles HLS conversions: a conversion whose worker is restarted or killed leaves its video PROCESSING forever (the watchdog only covers a hung FFmpeg in a live task), and plugin runs for it wait up to `HLS_CONVERSION_TIMEOUT` before they fail. Mark such videos ERROR like `recover_plugin_runs` does for runs (the upload is still on disk, so a re-queue is possible), from the same hook. Found 2026-11-13.
- [ ] An automatically re-queued run is continued in the name of the video's owner, because `PluginRun` does not record who started it. For an admin's run on another user's video the objects the task creates then belong to the owner. Add a `started_by` field if that matters. Found 2026-11-13. ([plugin_runs.py](../../backend/src/backend/backend/plugin_runs.py), `_requeue`)
- [ ] Plugin dependencies are detected by hard-coded parameter names (`object_tracker_id`, `object_tracker_run_id`). Declare them on the serializer or task instead. (code · `plugin_manager.py` → [backend/plugin-runs.md](../components/backend/plugin-runs.md))
- [ ] Progress is enforced monotonic per run, so a task that makes several analyser calls with different `progress_range`s can suppress later phases. Add a phase field if tasks start doing this. (code · `analyser_client.py` → [backend/plugin-runs.md](../components/backend/plugin-runs.md))
- [ ] A video deleted between its conversion's final `DONE` write and the automatic `thumbnail` run logs `Failed to schedule automatic plugin` with an `IntegrityError` traceback at ERROR. Harmless, but noise. Found 2026-10-30. (code · [convert_video.py](../../backend/src/backend/backend/tasks/convert_video.py), end of `_convert_video_to_hls`)
- [ ] Add `db_index=True` to `PluginRun.task_id` if it is ever queried, and optionally validate the format. (code · `models.py` → [backend/plugin-runs.md](../components/backend/plugin-runs.md))

## Scheduled cleanup (orphans, temp files)

- [ ] **Turn on deletion in the scheduled cleanup.** `cleanup_orphans` runs daily from the `celery-beat` service and only reports (log events `media.orphan`, `predictions.orphan`, `uploads.orphan` and their `*.orphans` summaries). After the first reports on dev and prod look right (`./manage.sh <env> shell backend`, then `python3 backend/src/backend/manage.py cleanup_orphans` for a listing), set `ORPHAN_CLEANUP_DELETE=true` in `/opt/deploy/.env.<env>`. ([cleanup.py](../../backend/src/backend/backend/cleanup.py), [settings.py](../../backend/src/backend/sportvid/settings.py))
- [ ] The scheduled cleanup covers `MEDIA_ROOT`, `/predictions` and leftover plugin-run uploads. Still open: `/cache` (`DATA_CACHE_ROOT`, `<result pk>.json`) whose `PluginRunResult` is gone, the analyser's `/data` (see INFERENCE.md › Analyser), and replacing the cleanup done inline in `PluginRunDelete`. (code · `plugin_run.py` → [backend/plugin-runs.md](../components/backend/plugin-runs.md))
- [ ] **`/tmp`**: backend, Celery and beat mount `/tmp` as tmpfs (emptied on restart, RAM only), and plugin-run uploads no longer go there (`549e9560`). Still open: Ray's logs in the `inference_ray` container's `/tmp/ray` can grow without limit, see [INFRA.md › Ray logs](INFRA.md#ray-logs-in-the-inference_ray-containers-tmp). Updated 2026-11-17.

## HLS conversion

- [ ] Deleting a video **at the model level** (cascade from deleting a user, Django shell, admin) doesn't release the owner's storage; only the views do. The files are removed since `8b856055`. `recompute_storage_usage --apply` corrects the counter. ([models.py:229](../../backend/src/backend/backend/models.py#L229))
- [ ] Tune the FFmpeg thread count (`"threads": 0`). (code · `convert_video.py` → [backend/videos-and-files.md](../components/backend/videos-and-files.md))
- [ ] Decide on segmented `.m4s` output (`hls_segment_filename`, `independent_segments`) vs a single fmp4. (code · `convert_video.py` → [backend/videos-and-files.md](../components/backend/videos-and-files.md))

## Data transfer backend ↔ analyser

- [ ] **Improve data transfer over the gRPC interface.**
  - Allow multiple files/byte objects per upload, for upload and conversion/processing. This avoids duplicate videos and constant archiving/unpacking.
  - Change the data structures for video and tracking data (see `video_asset_data.py` for video data transfer). The directory-based asset model (`video_asset_manager.py`) may fit better than archives. (code · `convert_video.py` → [backend/videos-and-files.md](../components/backend/videos-and-files.md))
  - `VideoAssetData.media_filename` should become a list once segmented fmp4 is used. (code · `video_asset_data.py` → [packages.md](../components/packages.md))
  - Tracking data goes through the FSHandler (zipped) on every upload. Consider sending binaries. (code · `posdata_convert.py` → [backend/videos-and-files.md](../components/backend/videos-and-files.md))
  - Stream large results chunk by chunk (position data, tracker output) instead of one JSON or array blob. (code · `inference posdata_convert.py` → [inference/plugins.md](../components/inference/plugins.md))

## Data model and storage

- [ ] Squash the Django migrations again: `0001`–`0046` are squashed, and `0047`–`0072` have been added since.
- [ ] Record a backend task version in `PluginRun.provenance` as well. T15 asks for it, but backend tasks have no version attribute yet; today provenance holds the validated parameters and the Ray plugin versions.
- [ ] Build storage roots from settings (`DATA_OUTPUT_PATH`) instead of 37 literal `"/predictions/"` strings (T14, counted 2026-10-30). (audit V6)
- [ ] `Video.clone()` is marked FIXME and is never called. It passes `to_dict()` output, which includes non-field keys such as `num_timelines` and `has_tracking_data`, straight into `objects.create`. Fix or remove it. (code · `models.py` → [backend/videos-and-files.md](../components/backend/videos-and-files.md))

## Live events (SSE)

- [ ] Publish events in `transaction.on_commit(...)` so rolled-back saves aren't announced. (code · `signals.py` → [backend/plugin-runs.md](../components/backend/plugin-runs.md))
- [ ] The in-memory dedup `_last_published` is per process and can suppress legitimate events. Simplify it or move it to the cache. (code · `signals.py` → [backend/plugin-runs.md](../components/backend/plugin-runs.md))
- [ ] Make it explicit in code, not just in comments, that `.update()` paths must call `publish_*()`. (code · `signals.py` → [backend/plugin-runs.md](../components/backend/plugin-runs.md))
- [ ] Give the owner cache in `owner_id_for_video()` a short TTL (e.g. 300 s). Today its entries live for the cache default of 24 h (`CACHES` `TIMEOUT`), not forever as the code comment says. (code · `events.py` → [backend/plugin-runs.md](../components/backend/plugin-runs.md))
- [ ] Add a backoff or counter for repeated Valkey publish failures. (code · `events.py` → [backend/plugin-runs.md](../components/backend/plugin-runs.md))
- [ ] Document that cache operations are best-effort and must never block tasks, or give them explicit timeouts. (code · `events.py` → [backend/plugin-runs.md](../components/backend/plugin-runs.md))
- [ ] Limit cancellation-watcher threads (bounded pool or one shared watcher per resource type), because many short-lived watchers create many threads. (code · `events.py` → [backend/plugin-runs.md](../components/backend/plugin-runs.md))

## Logging

- [ ] nginx doesn't set `X-Request-ID`, so the backend generates the ID and the nginx access log can't be matched to it. Optional: `proxy_set_header X-Request-ID $request_id;` in `proxy/nginx.conf` and `frontend/default.conf` (the backend keeps a valid incoming ID), plus `$request_id` in the access log format. The proxy is shared by prod and dev, so this is a `manage.sh shared` change.
- [ ] Most older log calls still put IDs into the message text (`"... %s", video_id_hex`); move them to `log_event` fields when the code is touched. Switch the console format to JSON only if the logs are shipped somewhere that parses them (today: Docker's json-file driver only).
- [ ] Nothing checks that a cancelled task really stopped; the logs make it traceable (`plugin_run.cancel` → `cancel.received` / `plugin_run.cancelled`). A run or conversion that keeps going after its row is gone would need a periodic check (the `celery-beat` service now exists for it).

## Tests

- [ ] Characterization tests for export (`video/export`, golden files of the CSV/zip/ELAN output) (T17, ADR 0006). The suite in `tests/` (961 tests on 2026-11-17, not recounted since; run in CI) covers auth/authorization, accounts, settings, quotas, reconciliation, timeouts, the plugin catalogue, provenance, upload → HLS enqueue, the plugin run lifecycle, orphan cleanup, plugin-run uploads, analyser uploads and the data-package round trip. Since `c1e00c88` there is also an end-to-end test against dev (`tests/e2e/`, upload → `object_tracker`/`team_clustering` plus Prometheus checks), started by hand through the `e2e_dev` workflow (INFRA.md). (audit V1)

## Done

`eae0c0ac` and `7066f1bb` were merged into `develop` directly on 2026-12-03 (`653cc3aa`, `e32ca7a7`), not deployed yet. `7703ea39`, `1b038fa1` and `1ff1d803` came from PR #50, merged into `develop` on 2026-12-03 (`61b25426`), not deployed yet. Items with `8b856055`, `087c17e1`, `9ea49c06` or `549e9560` came from `fix/job-reliability`, merged into `develop` on 2026-11-17; `75fc36ec` was merged on 2026-11-19. All of them are deployed on dev (`deploy-dev` @ `121bb325`, 2026-11-19), not on prod. All other hashes are deployed on both servers with `0635f1f1` (2026-11-06).

- [x] Interrupted plugin runs are re-queued once ([backend/plugin-run-requeue.md](backend/plugin-run-requeue.md) steps 1, 2, 4): reconciliation marks them UNKNOWN with `failure_reason` `interrupted` and re-queues them when a worker of every queue answered; it also runs on `worker_ready`. Not re-queued: second interruption, uploaded files, stored results, older than `PLUGIN_RUN_REQUEUE_WINDOW` (24 h, 0 = off). `PluginRun.request_parameters` keeps the submitted parameters, because the validated ones cannot be validated again (the `object_tracker` serializer adds checkpoints and rejects its own output); migration `0072` (`8b856055`, `tests/jobs/test_plugin_run_requeue.py`).
- [x] HLS limits are enforced inside the task: `ConversionWatchdog` kills FFmpeg after `HLS_CONVERSION_TIMEOUT` (2 h) or `HLS_STALL_TIMEOUT` (10 min without a progress line), which also ends a hung FFmpeg when Valkey is down; the unenforced `time_limit`/`soft_time_limit` are gone (`8b856055`, `tests/jobs/test_conversion_watchdog.py`).
- [x] Scheduled cleanup: `cleanup_orphans` (daily, Celery beat) reports files under `MEDIA_ROOT` without a row, and removes them with `ORPHAN_CLEANUP_DELETE`; `manage.py cleanup_orphans [--delete]`. It replaces `cleanup_upload_orphans`, which was never scheduled and would have deleted the archives of all converted videos. `plugin/run/new` removes its temp folder when it rejects an upload (`8b856055`, `tests/storage/test_orphan_cleanup.py`). It refuses to delete when the database looks empty or unreadable (`087c17e1`), and also covers plugin results under `/predictions`, skipping results younger than `PLUGIN_RUN_TIMEOUT`; `--store media|predictions|all` (`9ea49c06`).
- [x] `add_results=false` is read as a boolean in `plugin/run/result/list`, `plugin/run/list` and `plugin/list` (`utils.api.query_flag`). The analysis view relied on the bug for scalar timelines and the shot list's thumbnails; it now requests that data (FRONTEND.md) (`8b856055`, `tests/api/test_flags_uploads_and_deletes.py`).
- [x] Plugin cleanup ([inference/plugin-cleanup.md](inference/plugin-cleanup.md)): the 12 specific backend tasks without a deployed Ray plugin (whisper, clip, x_clip, ocr, shotdetection, audio_rms, audio_freq, color_analysis, shot_type_classification, face_clustering, insightface_identification, cluster_to_scalar) and the standalone `bytetrack` task and serializer are gone; 13 backend plugins remain. With them went the open items about the `bytetrack` task, the shot-detection timeline name and the `extract_all` bug of `color_analysis`/`shot_type_classification` (`75fc36ec`).
- [x] Plugin-run uploads (`file_<name>` fields of `plugin/run/new`) go to `DATA_CACHE_ROOT/plugin_uploads`, which the workers mount, instead of the backend container's tmpfs `/tmp`; the payload carries string paths, tasks read them through `uploaded_file_path()` (only paths inside that folder), `run_plugin` removes the folder when the run ends (not on a retry), the view when the run cannot start, and the daily cleanup sweeps leftovers (`--store uploads`) (`549e9560`, `tests/jobs/test_plugin_uploads.py`).
- [x] Deleting a video row removes its HLS folder, archive and converted files in `post_delete`, not only the upload (`8b856055`).
- [x] `tracking_data/upload` removes the row and file when `posdata_convert` cannot start and answers 400 `validation_error` (`8b856055`).

- [x] `TaskAnalyserClient`'s gRPC error paths mark the run ERROR through `_fail_run()` (queryset update plus explicit live event) instead of `save()`, which inserted a deleted run again; one `analyser.grpc_error` line with the call and status code replaces seven copies of the old log call (`eec7bcf`, `tests/characterization/deletion/test_analyser_errors.py`).
- [x] Request IDs: `backend.middleware.RequestIdMiddleware` binds `request_id` to every log line of an API request and returns it as `X-Request-ID`; Celery tasks enqueued during the request carry it in the `sportvid_request_id` message header and log it too (`812e46a`, `tests/observability/test_request_id.py`).

- [x] Correlation IDs on log lines (ADR 0006 decision 4): `backend/log_context.py` binds `video_id`, `plugin_run_id`, `job_id` and `task_id` per thread, and the console formatter appends them as `key=value` before any traceback. Bound in `convert_video_to_hls`, `run_plugin`, the analyser poll and the cancellation watcher's thread. Deletions log revoke vs cancel: `plugin_run.cancel` / `video.conversion.cancel` with `stage` (queued/running/processing), `revoked` and `cancel_sent`; the task side logs `cancel.received`, `plugin_run.cancelled` (`source` valkey/db_fallback) and `video.conversion.cancelled` (`c3fa32b`, `tests/observability/`).
- [x] "Pending deletion" without a new state (decided 2026-10-30): the missing row is the marker. `video/delete` and `plugin/run/delete` delete the row before they revoke and cancel; the conversion subscribes before it first reads the video and ends a deleted video's conversion quietly after removing its own files; the analyser poll aborts the job when its progress write finds no row. `video/delete` now also cancels the video's active plugin runs, `plugin/run/delete` the runs derived from a deleted upload, and `run_plugin`'s status writes no longer re-insert a deleted run or erase its `task_id`. A delete right after an upload no longer fails it or leaks quota (`f7d55dd`, `tests/characterization/deletion/`). A `deletion_requested_at` field with deferred cleanup was not needed; reconsider it together with the scheduled cleanup if file removal moves out of the request.

- [x] V5/V9 T1/T13 every API view goes through one wrapper, `backend/utils/api.py` (`ApiView` for the 78 class views, `api_function` for the user views): login check (401), JSON body as `request.data` (400 `wrong_request_body`), uncaught exceptions (500 `internal_error`), and a real status code for every error from its `type` (`ERROR_STATUS`). The inline login checks and 40 copies of the JSON decoding are gone; `decode_auth.py` is deleted. Errors that used to be HTTP 200 carry `X-Legacy-Error-Status`, which the frontend's axios instance hands to the stores as before (FRONTEND.md). Guard tests: every route uses the wrapper, no inline login check, every error type has a status (`274bdf5`, `tests/api/test_api_view.py`).
- [x] Denied objects answer 404 like missing ones: all 44 object endpoints of the authz matrix, including 11 that used to log a `DoesNotExist` traceback and answer 500; anonymous requests answer 401 on all 50 (`274bdf5`, `tests/authz/test_object_access.py`).
- [x] ADR 0001 decision 3: no view compares role strings any more; `video.py`, `plugin_run.py` and `tracking_data.py` use `readable()`/`writable()`/`can_read_all()`. Renaming another user's video now answers `not_exist` instead of `not_authorized` (`274bdf5`).
- [x] `exclude_types[]` is not misnamed: it leaves the listed types out and returns the rest without data, the light listing the analysis view has used since `7168eff`. The misleading TODO is replaced by a comment, and `tests/plugins/test_plugin_run_result_list.py` pins the behaviour; nothing renamed (`274bdf5`).
- [x] Removed the legacy `Parser` (`utils/parser.py`), its imports and the commented-out `export_parser` blocks in 14 tasks (`274bdf5`).
- [x] Plugins are registered in `BackendConfig.ready()` (`import backend.tasks`), not through `views/__init__.py`; `django.setup()` alone registers all 25 (`274bdf5`).
- [x] FFmpeg's stderr is no longer piped: it goes to the worker log, so it can't fill a pipe and block (`27e93f8`). The remaining hang on stdout is the open item under HLS conversion.
- [x] Plugin runs started while the video is still converting wait as WAITING (retry every 10 s, up to the conversion's 2 h limit, then `failure_reason` `video_conversion_timeout`); retries spent waiting don't count against the 30-min dependency wait (`274bdf5`, `tests/jobs/test_plugin_run_lifecycle.py`).
- [x] Researchers see only their own timeline segments, segment annotations, annotations, categories and annotation shortcuts, for now (decided 2026-10-30). The rule is `RESEARCHER_OWN_ONLY` in `backend/permissions.py`; it also closed `timeline/segment/annotation/list` and `annotation/shortcut/list`, which used to show researchers other users' entries (`274bdf5`, `tests/authz/test_researcher_scope.py`). Calibration assets and shortcuts stay owner-only in their list views, as before.
- [x] Admins can delete other users' plugin runs by ID (decided 2026-10-30); `plugin_list: ["all"]` still means the caller's own runs, and storage of a cascaded upload is released for its owner (`274bdf5`).
- [x] `shortcut/create` works again (get-or-create by key combination; accepts the store's `key` string or a `keys` list), and `annotation/shortcut/create` binds keys to one annotation, sharing its logic with `annotation/shortcut/update`; the store indexes created shortcuts by keys (`274bdf5`, `tests/api/test_shortcuts.py`).
- [x] Legacy `annotation_name` branches of `timeline/segment/annotation/create` and `/toggle` set the owner and video of the annotations and categories they create (`274bdf5`, `tests/api/test_endpoint_fixes.py`).
- [x] `video/analysis/setselected*` create a missing `VideoAnalysisState` instead of raising `IntegrityError` (`274bdf5`).
- [x] `calibration_assets/delete` no longer fails after deleting when the request carries `object_data` (`274bdf5`).
- [x] `cluster/item/delete` returns the IDs it actually deleted (`274bdf5`).
- [x] D2 removed the mis-wired routes `annotation/delete`, `annotation/category/update` and `annotation/category/delete` (`274bdf5`).
- [x] Uploaded files (`_files`) reach plugins that have a parameter serializer (`274bdf5`, `tests/plugins/test_plugin_run_api.py`).
- [x] D7 the sync plugin path (`run_async=False`) passes the validated parameters (`274bdf5`, `tests/plugins/test_plugin_manager.py`).
- [x] V7 debug `print()` calls in `views/timeline.py` and `views/video_export.py` are `logger.debug`; the unused `debug_task` in `sportvid/celery.py` is gone (`274bdf5`). The production log level is in INFRA.md › Logging.
- [x] T17 tests for upload → HLS enqueue, the plugin run lifecycle (worker state machine, `plugin/run/new`, `plugin/run/delete`) and the data-package round trip; the stub `backend/tests.py` is deleted (`274bdf5`).
- [x] HLS encoding picks NVENC or libx264 by `HLS_ENCODER` (`auto` probes once per worker); decoding stays on the CPU by design (`a0abb17`, `tests/jobs/test_hls_encoder.py`).

- [x] 🔴 B8 `tracking_data/delete` with `id: "all"` deletes only the caller's data (`c2c8058e`).
- [x] 🔴 B1 admin branches of `user/update`, `user/delete` and `user/list` require the admin role (`e75fece7`).
- [x] 🔴 B2 every request ID is resolved through `backend/permissions.py` (`readable()`/`writable()`), including IDs inside plugin parameters and the segment-annotation views; `tests/authz/` covers 49 endpoints (`09f9f0ed`, ADR 0001).
- [x] 🔴 B4 `manage.py reconcile_plugin_runs` runs once before gunicorn; `ready()` no longer touches the DB or Celery (`3c098fdc`).
- [x] 🔴 B7 `CsrfViewMiddleware` on, axios sends `X-CSRFToken` (`e7834d1f`).
- [x] 🔴 B5/S1/S2 one settings file for all environments: `ENVIRONMENT` selects local/dev/prod, credentials come from env, servers fail closed, `check --deploy` is clean with server settings (`d8cafef8`, ADR 0002).
- [x] S3 password validators on registration and password change, admin approval of new accounts, `user_add` with `getpass` and `--role` (`43c6fcfa`, ADR 0008).
- [x] S4 quotas: uploads checked against `max_storage_size` (413 `quota_exceeded`), plugin uploads capped at `max_file_size`, `manage.py recompute_storage_usage` (`8f913395`).
- [x] V3 plugin runs end after `PLUGIN_RUN_TIMEOUT` (12 h): the analyser poll aborts the job and marks the run ERROR, since the threads pool ignores Celery time limits (`e4702ee4`).
- [x] V4 `PluginRun.parameters` and `PluginRun.provenance` (migration 0061) (`bc14309a`, ADR 0004).
- [x] Final HLS conversion method (DASH/fmp4 → playlist and segment files). The Valkey cleanup after a video is deleted, listed here before, does not exist; see INFERENCE.md › Analyser › Old copies in `/data`.
- [x] Option to stop plugin execution (Ray request cancellation).
- [x] Progress bar for plugin execution (custom metric, Valkey progress channel).
- [x] Upload extension check: case-insensitive, and it picks the allowed extension the name ends with, so `GX010001.MP4` (the GoPro default), `u17.final.mp4` and `game_1.positions.csv` are no longer rejected as `wrong_file_extension`. The video and tracking-data views store the matched extension; the EAF import checks against a tuple instead of a substring (`7703ea39`).
- [x] Analyser failures reach the run: ERROR records `failure_reason` `analyser_<cause>` (`plugin_failed`, `input_not_found`, `plugin_not_deployed`, `inference_unreachable`, `inference_timeout`, `invalid_response`), an analyser restart `analyser_job_lost`. `run_analyser` raises the reason instead of returning `None` (a run deleted meanwhile still returns `None`) and fails with `analyser_missing_output` when an output is missing. The analyser's text goes to the log only (`1b038fa1`).
- [x] Ruff in the dev group and CI (`ruff check`, rules in `pyproject.toml`): syntax errors, `is` with literals, undefined names, repeated dict keys, silent redefinitions. The first run fixed `tracking_data_new.get_content_as_string` (`is b''`), the duplicate `flat_dict`, two repeated `config_lut` keys and duplicate imports; `floodlight_convert` is exempt (INFERENCE.md › Other plugins) (`1ff1d803`).
- [x] Ruff second stage: F401 (unused imports, `__init__.py` exempt), F841 (unused variables) and E722 (bare `except:` → `except Exception:`), 361 findings fixed; 19 Ray plugin fingerprints re-pinned without a version bump (`eae0c0ac`, merged into `develop` on 2026-12-03 as `653cc3aa`).
- [x] Claude Code `Stop` hook: runs Ruff on the Python files changed in the working tree when Claude finishes a turn, and blocks the stop once on findings so they get fixed (`.claude/settings.json`, `.claude/hooks/ruff_on_stop.sh`; tracked since `7066f1bb`, merged into `develop` as `e32ca7a7`). Added 2026-12-03.
- [x] Video uploads accept the common containers (`.mp4 .m4v .mov .mkv .webm .avi .mts .m2ts .ogv`, `utils/upload.VIDEO_EXTENSIONS`), since every upload is re-encoded anyway. The conversion reads the metadata with ffprobe instead of imageio, which crashed on `.m4v`/`.mts`/`.m2ts` and now also reports the displayed size of rotated phone videos, and forces `pix_fmt yuv420p`: 10-bit HEVC/HDR footage failed with NVENC in any container (branch `fix/video-upload-formats`).
