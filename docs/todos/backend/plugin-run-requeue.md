# Plan: re-queue plugin runs interrupted by a crash or restart

Status: steps 1, 2 and 4 implemented (`8b856055`, on `develop` since 2026-11-17, deployed on dev 2026-11-19, not on prod). Step 3 ("Restart") is open and split: the API in [BACKEND.md › Plugin runs and Celery jobs](../BACKEND.md#plugin-runs-and-celery-jobs), the button in [FRONTEND.md › Plugin runs](../FRONTEND.md#plugin-runs) (frontend work waits, see FRONTEND.md). The text below is the plan as written on 2026-11-03 against `develop` @ `d91505eb`; its line links are from then.

Where the implementation differs from the plan:

- **Parameters.** The plan re-validated `run.parameters`. That fails: serializers add server-side values (the `object_tracker` serializer rejects its own output). Runs now also store `request_parameters`, the parameters as submitted, and a re-queued run is validated from those like a new run. Runs from before migration `0072` have none and are not re-queued.
- **Two steps.** Reconciliation first marks orphans UNKNOWN with `failure_reason.type == "interrupted"` (needs one answering worker), then re-queues interrupted runs (needs a worker of every queue in the same inspect replies). So a run marked while the gpu worker was still starting is re-queued by the next pass.
- **Partial results.** Runs that already have `PluginRunResult` rows are skipped (`has_results`), not cleaned up.
- **No lock.** Instead of a Valkey lock, every status change is a compare-and-set on the row, and the candidates are read before the workers are asked.
- **Migration** is `0072`, not `0069`. Reasons are stored as `failure_reason.details.not_requeued`, not as separate codes.

## Current behaviour

- `run_plugin` is a plain `@shared_task(bind=True)` with Celery's default early ack ([plugin_manager.py:371](../../../backend/src/backend/backend/plugin_manager.py#L371)). The message leaves Valkey as soon as a worker takes it, so a worker crash or restart loses the task.
- At backend start, `manage.py reconcile_plugin_runs` runs before gunicorn ([docker-compose.dev.yml:349](../../../docker-compose.dev.yml#L349)). `reconcile_plugin_runs()` sets every RUNNING/WAITING run that no worker holds to UNKNOWN and publishes the change ([plugin_runs.py:47](../../../backend/src/backend/backend/plugin_runs.py#L28)). Nothing re-queues it; the user has to start a new run.
- Restarting only `celery-io`/`celery-gpu` leaves their runs RUNNING until the next backend start, because reconcile only runs there.
- QUEUED runs are skipped on purpose: their message may still wait in the broker ([backend/plugin-runs.md › Recovery](../../components/backend/plugin-runs.md#recovery)). But the server Valkey has no volume and no persistence ([docker-compose.dev.yml:112](../../../docker-compose.dev.yml#L112), [docker-compose.prod.yml:111](../../../docker-compose.prod.yml#L111)), so after `manage.sh … down` or a recreated container the queue is empty and those runs stay QUEUED forever.

## Rejected: Celery redelivery (`acks_late` + `reject_on_worker_lost`)

With a Redis/Valkey broker, an unacked task is redelivered after `visibility_timeout` (default 1 h). Plugin runs may take up to `PLUGIN_RUN_TIMEOUT` = 12 h ([settings.py:69](../../../backend/src/backend/sportvid/settings.py#L69)), so every run longer than an hour would start a second time while the first is still going. Raising the timeout above 12 h avoids that, but then a crashed run comes back only after up to 12 h.

## Risks a blind re-queue would run into

- **Crash loops.** If the run caused the crash (out-of-memory error on a large video, GPU fault), re-queuing it takes the worker down again on every start.
- **Uploaded files.** `_recordable_parameters` stores only the original names of `_files`, and the temporary upload paths are gone after the run ([plugin_manager.py:77](../../../backend/src/backend/backend/plugin_manager.py#L77)). Such runs can't be replayed.
- **Every deploy restarts the workers.** Each push to `deploy-dev`/`deploy-prod` would restart every run in progress from 0 %.
- **Changed code.** The stored `parameters` were validated by the previous release's serializer.
- **Double execution.** A worker that answers `inspect()` too slowly looks like it holds nothing, so its run would be re-queued while still running.

## Plan

### 1. Bounded automatic re-queue in `reconcile_plugin_runs`

Keep the same `PluginRun` row, so the frontend keeps tracking it. Re-queue an orphaned RUNNING/WAITING run only if all of these hold:

1. **It hasn't been restarted before.** Add `PluginRun.restart_count` (migration `0069`) and allow one automatic retry. On a second interruption, leave the run UNKNOWN with `failure_reason` `{"code": "interrupted_twice"}`.
2. **It had no uploaded files.** If `parameters` contains `_files`, leave the run UNKNOWN with `failure_reason` `{"code": "interrupted_with_uploads"}`.
3. **Its parameters still validate.** Run `PluginManager.validate_parameters(run.type, run.parameters)` against the current serializer. On a `ValidationError`, leave the run UNKNOWN with the errors in `failure_reason`.
4. **The interruption was recent.** Require `update_date` within a window, e.g. 24 h, so a long outage doesn't start old runs unexpectedly. Make the window a setting.
5. **The video and its owner still exist.** The cascade covers deleted videos; check the user explicitly.

To re-queue a run:
- reset `progress`, `eta_seconds` and `failure_reason`, set the status to QUEUED and increment `restart_count`;
- rebuild the payload like `PluginManager.run` does ([plugin_manager.py:259](../../../backend/src/backend/backend/plugin_manager.py#L259)) and enqueue `run_plugin`;
- store the new `task_id`;
- publish through `publish_plugin_run`, because `.update()` skips `post_save`.

Factor the payload building out of `PluginManager.run` so both paths share it. Log one `plugin_run.requeue` line per run with `restart_count` and, when a run is skipped, the reason.

**To check before implementing:** whether any task writes `PluginRunResult` rows or `DataManager` data before it finishes. `object_tracker` creates results in its task body ([tasks/object_tracker.py:69](../../../backend/src/backend/backend/tasks/object_tracker.py#L69)). If a task can leave partial results behind, delete them before re-queuing, or skip runs that have results.

**Against double execution:** reconcile already gets no answer (`None`) when no worker replies and then changes nothing. Also wait until every expected worker (`io@…`, `gpu@…`) has answered `ping()` before re-queuing; otherwise only mark runs UNKNOWN, as today.

### 2. Reconcile after a worker-only restart

Run the same reconciliation from a `celery.signals.worker_ready` hook (on one queue only, or guarded by a short Valkey lock), so restarting only `celery-io`/`celery-gpu` also recovers its runs. Keep the backend-start call as well.

Optional: on `worker_shutting_down` (a clean stop, e.g. a deploy), mark the worker's active runs as interrupted right away. This makes the interruption visible before the next start. It doesn't replace reconcile, because a crash or out-of-memory kill sends no signal.

### 3. "Restart" for UNKNOWN runs (API + frontend)

Add `plugin/run/restart` (id list, same write permission as `plugin/run/delete`). It uses the same checks and re-queue code as step 1, but without the attempt limit and the time window, because the user asked for it. Runs with uploaded files return `restart_needs_uploads`; the frontend then opens the plugin form again. Add a button to `ModalPluginRun.vue`/`ModalStatus.vue` for runs with status UNKNOWN (with en/de strings).

### 4. Stop losing QUEUED runs (server Valkey)

Give the `valkey` service in `docker-compose.{dev,prod}.yml` a data volume (`${DATA_PATH}/valkey:/data`) and `--appendonly yes`. Do the same in the local compose files, or leave them as they are on purpose. See also [INFRA.md](../INFRA.md).

Fallback if persistence isn't wanted: in reconcile, also re-queue QUEUED runs whose `task_id` is no longer in the broker queue (`LRANGE` on the `io`/`gpu` lists) and that no worker holds.

## Tests (`tests/plugins/` and `tests/jobs/`)

- Re-queue: an orphaned run goes QUEUED with `restart_count == 1` and a new `task_id`; `run_plugin.apply_async` is mocked.
- A second interruption leaves the run UNKNOWN with `interrupted_twice`.
- Skipped cases: `_files`, invalid parameters, a run older than the window, a deleted user. Each leaves the run UNKNOWN with its reason.
- No worker answers: nothing changes. Only part of the workers answers: only marked UNKNOWN, nothing re-queued.
- The `worker_ready` hook calls reconcile once.
- `plugin/run/restart`: permissions, an UNKNOWN run is re-queued, the upload case returns `restart_needs_uploads`.
