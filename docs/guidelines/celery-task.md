# Celery task

Use it for work whose duration grows with video length, anything that shouldn't block a request, and scheduled (periodic) jobs. Plugin tasks have their own guideline: [plugin-backend-task.md](plugin-backend-task.md).

## Rules

- **T9:** the request only enqueues and returns an ID; the work runs in a task.
- **T12 — enforce your own time limit.** The workers run `--pool=threads`, which **ignores** Celery's `time_limit`/`soft_time_limit`. Check elapsed time inside the task's loop, give every external call a timeout, or use a watchdog as `ConversionWatchdog` in `tasks/convert_video.py` does. Don't rely on decorator limits.
- **Safe to run twice.** Tasks can be re-queued after a crash or restart. Check the current state in the DB before doing work, and use compare-and-set updates (`filter(status=…).update(…)`) for status changes.
- **Deleted rows end the task quietly.** The missing row is the marker for "deleted": if the row is gone, clean up your own files and return without an error. Don't `save()` a row you loaded earlier, since that re-inserts a deleted row; use `QuerySet.update()` (and publish the live update yourself, [live-events.md](live-events.md)).
- Pass IDs (hex strings), not model instances, as task arguments.

## Steps

1. Write the task in `backend/…/backend/tasks/<name>.py` and import it in `tasks/__init__.py`:
   ```python
   from celery import shared_task

   @shared_task(bind=True)
   def my_job(self, video_id_hex):
       ...
   ```
2. Pick the queue: `io` (default; I/O-bound work and all plugin runs) or `gpu` (GPU-bound, e.g. HLS conversion) with `queue="gpu"` on the decorator.
3. Enqueue from the view: `task = my_job.apply_async((video.id.hex,))`. Store `task.id` on the row if the user can cancel the job; cancellation uses `publish_cancel()` in `utils/events.py` (see `views/video.py` and `convert_video_to_hls`).
4. **Periodic job:** add an entry to `CELERY_BEAT_SCHEDULE` in `sportvid/settings.py` (the `celery-beat` service runs it), e.g. the daily `cleanup-orphans`. Make it report first and delete only behind a setting, as `ORPHAN_CLEANUP_DELETE` does.
5. Bind correlation IDs and log events ([logging.md](logging.md)).
6. Restart `backend celery-io celery-gpu celery-beat`.
7. Test it with the broker stubbed (`tests/jobs/` has examples, e.g. `test_conversion_watchdog.py`, `test_plugin_run_requeue.py`).

## Done when

The task is imported in `tasks/__init__.py`, has an enforced limit, a test covers the run, the "row deleted" case and a second run, and the job shows up in `docker compose logs celery-io` (or `celery-gpu`) when triggered.

## Related

[live-events.md](live-events.md), [logging.md](logging.md), [backend-tests.md](backend-tests.md).
