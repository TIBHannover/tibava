# Logging

Use it whenever you write a log call in the backend, the analyser or a Ray plugin.

## Rules

- `logging.getLogger(__name__)`, never `print()` (the remaining ones are tracked in docs/todos/INFRA.md › Repo hygiene).
- **Levels mean something (T7):** `DEBUG` for detail (request inputs, parameters), `INFO` for state changes worth seeing in production, `WARNING` for recoverable surprises, `ERROR` only for real errors someone should look at. Don't log normal outcomes at ERROR, and don't log large payloads at INFO.
- **IDs go into fields, not the message text** (ADR 0006 decision 4):
  - Code that works on one video, run or job binds its IDs once with `log_context(...)` from `backend/log_context.py`; every record inside the block, from any module, ends in `video_id=… plugin_run_id=…`.
  - An event with its own data uses `log_event(logger, "<area>.<event>", key=value, …)` with a dotted event name, e.g. `log_event(logger, "plugin_run.cancel", plugin_run_id=run_id, stage="queued")`.
- API requests carry a `request_id` automatically (`backend/middleware.py`), and Celery tasks enqueued during the request inherit it. Don't generate your own.
- A new thread starts without the context: start it with `contextvars.copy_context().run(...)` to keep the caller's IDs.
- `log_context.py` is loaded by the `LOGGING` config before the apps are ready; it must not import Django models.
- Older code still puts IDs into the message (`"... %s", video_id_hex`); move them to fields when you touch it.

## Example

```python
import logging
from backend.log_context import log_context, log_event

logger = logging.getLogger(__name__)

with log_context(video_id=video.id.hex, task_id=self.request.id):
    logger.info("conversion started")
    ...
    log_event(logger, "video.conversion.timeout", level=logging.ERROR, reason=reason)
```

## Done when

Your new lines carry their IDs as fields, nothing new is logged at ERROR that isn't an error, and there is no `print()` in the diff. `tests/observability/` shows how to assert on log fields.

## Related

[debugging.md](debugging.md), [celery-task.md](celery-task.md).
