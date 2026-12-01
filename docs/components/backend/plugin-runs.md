# Plugin runs (`backend/plugin_manager.py`, `plugin_runs.py`, `utils/`)

How the backend schedules, tracks, cancels and recovers plugin runs, and how their status reaches the browser. Code: `backend/src/backend/backend/`.

## Plugin catalogue

`plugin_catalogue.py`: which plugins can run right now. A backend plugin can run only if every Ray Serve plugin its task calls (`Task.ray_plugins`) is deployed and running. The analyser reports the running Ray plugins and their versions (`list_plugins`); the answer is cached briefly.

If the analyser cannot be asked, `available_plugins()` returns None and callers keep the previous behaviour (offer and accept every registered plugin).

## Running a plugin (`plugin_manager.run_plugin`)

### Deleted runs

A run can be deleted at any point while its task runs; the missing row is the signal. `plugin/run/delete` and `video/delete` delete it before they publish the cancel, the analyser poll aborts the job when its progress write finds no row, and every status write goes through `_save_run()` (`TaskAnalyserClient`'s through `_fail_run()`), which never inserts the deleted run again.

- A run deleted while its task was queued: Celery still starts the already-dispatched task; instead of failing with `DoesNotExist`, the task exits without starting analyser work.
- `_save_run()`: a plain `save()` of a deleted row inserts it again, so the user's delete would be undone by the task's final status write. It writes the same fields with a queryset `.update()`, which skips `post_save`, so the live event is sent there. `task_id` is left out: the task may have read the run before `PluginManager.run` stored it, and writing back None would leave a later delete nothing to revoke.

### Waiting for the upload's conversion

The upload's HLS conversion still rewrites the video file, and a plugin reading it meanwhile fails (`InvalidDataError` in Ray). The run waits as `WAITING` until the conversion is done. Like the dependency wait, this comes before the `in_scheduler` guard.

### Dependencies between runs

Some plugins take another plugin run's id as input (`object_tracker_id` for `team_clustering` / `osnet_reid`, `object_tracker_run_id` for `kpi_computation`) and need that run's *results*, not just its id; submitting them while it is still `QUEUED` / `RUNNING` crashes. The frontend (`ModalPositionDataCreate.vue`) submits Team Assignment / Re-ID right alongside a freshly started Object Tracker run instead of waiting client-side, so the task reschedules itself with Celery's own retry until the dependency is `DONE` (or gives up if it errors or never finishes).

This is checked *before* the `in_scheduler` guard on purpose: that flag is a one-shot "already picked up" marker, so setting it first would make the task's own retry cancel itself the moment it fires.

### Status and progress

The run becomes `RUNNING` as soon as the worker has the job, before the (possibly slow) video upload to the analyser, so the UI shows a moving bar instead of sitting on `QUEUED`. Analyser-side progress is pushed from there on (`utils/analyser_client.py`): it is mapped into the task's `progress_range` and only written when it grows.

`analyser_client.py`'s poll loop waits with `Event.wait(timeout)`, which returns as soon as `cancel_event` is set, unlike a plain sleep.

### Run outcome

`PluginRun.outcome`: what a run that got through actually did, when that is more than its type says. Set by the task:

```json
{"variant": "<snake_case>", "details": {}, "notices": [{"type": "", "message": "", "details": {}}]}
```

`variant` names the method the run ended up with (e.g. `calibration_lens_solve` falling back to `no_lens`); `notices` are hints / warnings for a successful run, in the shape of `failure_reason`, so the frontend translates both alike. Null for runs that have nothing to add.

## Uploaded files

`plugin_uploads.py`: files uploaded with a plugin run (`plugin/run/new`, `file_<name>` fields).

They are kept on the backend's data volume (`DATA_CACHE_ROOT`), which the Celery workers mount too and nginx does not serve. `/tmp` would not do: it is a tmpfs per container, so the worker that runs the task cannot see the backend's files there.

The view stores `{"value": original name, "path": ...}` per field in `parameters["_files"]`, which it always sets itself, so a client cannot choose a path. A task reads an upload with `uploaded_file_path()`; `run_plugin` removes the folder when the run is over, and the scheduled cleanup (`cleanup.py`, `find_upload_orphans`) removes what a crashed worker left behind.

## Cancellation

`utils/cancellation.py`: stopping the Celery work behind plugin runs and videos that are being deleted, and logging how.

A queued task is stopped by revoke: the worker discards it when it would start. A task that is already running only stops on the cancel message its `cancellation_watcher` listens for. Both are sent, because the status read here can change before they arrive; the log's `stage` says which one is expected to take effect, so a task that kept going can be traced from its `plugin_run.cancel` or `video.conversion.cancel` line to the task's own `cancel.received` (or its absence).

`utils/events.py`, `cancellation_watcher(kind, resource_id)`: yields a `threading.Event` that is set the moment `publish_cancel(kind, resource_id)` is called, for the lifetime of the `with` block. It opens a Valkey pub/sub connection, subscribes to the resource's cancel channel, starts a daemon listener thread that sets the event (and optionally runs `on_cancel()` on that thread), and closes the connection when the block exits. The listener is not joined on purpose: it notices `stop` and exits within one `get_message()` timeout (<= 1 s), and waiting for that would make every normal completion pay up to a second for nothing.

## Live events

`utils/events.py`: server-sent-event fan-out between the Celery workers and the gunicorn processes. Plugin status / progress is written by the Celery worker, but the SSE stream that pushes it to the browser is held open by a *different* process (gunicorn). Valkey pub/sub is the bridge; it is already in the stack as the Celery broker, so nothing new is added to the deployment.

One channel per user keeps authorization trivial: a stream only ever subscribes to the channel of the user it authenticated as.

## Recovery

`plugin_runs.py`: recovery of plugin runs whose Celery task is gone.

When a worker restarts or crashes, the run it was executing stays `RUNNING` (or `WAITING`) in the database, because `run_plugin` is acknowledged when a worker takes it and is not redelivered. `recover_plugin_runs()` handles such runs in two steps:

1. **Mark**: `RUNNING` / `WAITING` runs that no worker holds become `UNKNOWN` with the failure reason `interrupted`. This needs one answering worker.
2. **Re-queue**: an interrupted run is started again, once, when that is safe (`_plan_requeue`, `PLUGIN_RUN_REQUEUE_WINDOW`). This needs an answer from a worker of every queue, so a worker that is merely slow to answer cannot make its runs look orphaned and start them twice. A re-queued run is validated again from `PluginRun.request_parameters` (`parameters` can't be: serializers add server-side values such as checkpoints).

It runs before gunicorn starts (`manage.py reconcile_plugin_runs`) and when a Celery worker becomes ready (`sportvid/celery.py`, in a thread, since the worker must keep answering the `inspect()` calls the recovery makes), never in `AppConfig.ready()`. Several passes may run at the same time: every status change is a compare-and-set on the row. The runs are read *before* the workers are asked, so a task that started between the two steps is in the answer and not taken for an orphan.

`QUEUED` runs are left alone: their task may still wait in the broker queue, which Celery's `inspect()` cannot see. The broker keeps its queue across restarts (Valkey append-only file, see the compose files).

## Open TODOs

- `plugin_manager.py` › `run_plugin`, dependency wait: plugin dependencies are detected by hard-coded parameter names (`object_tracker_id`, `object_tracker_run_id`). Declare them on the serializer or task instead.
- `utils/analyser_client.py` › progress write: progress is enforced monotonic per run, so a task that makes several analyser calls with different `progress_range`s can suppress later phases. If tasks start doing this, add a phase / sequence field to `PluginRun` and enforce monotonic progress per phase.
- `models.py` › `PluginRun.task_id`: add `db_index=True` if it is ever queried, and optionally validate the Celery task-id format.
- `views/plugin_run.py` › `PluginRunDelete`: deleting a `posdata_convert` run deletes its uploaded TrackingData (and the `kpi_computation` runs on it) inline. Move this into a dedicated task that cleans up orphaned runs and files.
- `signals.py`: `post_save` handlers call `publish_*()` directly, so a save inside a transaction that later rolls back is still announced. Publish in `transaction.on_commit(...)`.
- `signals.py`: the in-memory dedup `_last_published` is a plain dict per process; it does not deduplicate globally and can suppress legitimate events when other fields change. Simplify it or move it to the cache.
- `signals.py`: make it explicit in code, not just in comments, that `.update()` paths must call `publish_*()`.
- `utils/events.py` › `owner_id_for_video()`: give the owner cache a short TTL (e.g. `cache.set(key, owner_id, timeout=300)`); ownership changes or deletions can leave stale entries.
- `utils/events.py` › `publish()`: fire-and-forget, but repeated failures are only logged. Add a backoff or a counter.
- `utils/events.py`: cache get/set can block if the cache is misconfigured. Document that these operations are best-effort and must not block tasks, or give them explicit timeouts.
- `utils/events.py` › `cancellation_watcher`: nothing limits the threads created by many short-lived watchers, and with a slow Valkey or flaky network (`get_message(timeout=1.0)`) they can pile up. Use a bounded pool, one shared watcher per resource type, or a per-process limit.
