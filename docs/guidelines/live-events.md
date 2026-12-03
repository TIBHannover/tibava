# Live events (SSE)

Use it when the browser should see a change without reloading: run status, progress, a new or deleted object.

## How it works

The browser keeps one stream open on `/api/events/stream` (`frontend/src/stores/event_stream.js`). The backend publishes per-user messages through Valkey pub/sub (`backend/…/backend/utils/events.py`): `publish_plugin_run()`, `publish_plugin_run_deleted()`, `publish_video()`. `post_save` on `PluginRun` and `Video` publishes automatically (`signals.py`).

## Rules

- **`QuerySet.update()` skips signals.** After `PluginRun.objects.filter(…).update(…)`, call `publish_plugin_run(run)` yourself, as `_mark_running` in `plugin_manager.py` does.
- Publishing is best effort: it must never block or fail a task.
- A new kind of event gets a `publish_<thing>()` helper next to the existing ones, plus a handler in `event_stream.js` (frontend: trivial edits only for now, see [plugin-frontend.md](plugin-frontend.md)).
- Known gaps (docs/todos/BACKEND.md › Live events): events are published outside transactions, and the in-memory dedup is per process. Don't build on either.

## Done when

With the UI open, the change appears without a reload, and `docker compose logs backend` shows no publish errors.

## Related

[celery-task.md](celery-task.md), [api-endpoint.md](api-endpoint.md).
