# API, access rules and logging (backend)

Conventions every API view relies on. Code: `backend/src/backend/backend/` (`utils/api.py`, `permissions.py`, `log_context.py`, `middleware.py`, `views/`).

## ApiView

`utils/api.py`: authentication, JSON bodies and error status codes for every API view, in one place (ADR 0005 decisions 2 and 3, rules T1 and T13). A view subclasses `ApiView` instead of `django.views.View` and gets:

- login required (401 `not_authenticated`), unless the class sets `public = True`;
- for POST, the JSON body as `request.data` (400 `wrong_request_body` if it isn't a JSON object); upload and form views set `json_body = False` and read `request.POST` / `FILES`;
- an uncaught exception answers 500 `internal_error` and is logged;
- every error response `{"status": "error", "type": ...}` gets the status code that `ERROR_STATUS` gives its type; errors without a type are server errors (500).

Function views use the `api_function` decorator, which does the same.

## Access rules

`permissions.py`: who may access an object.

| Role | Own objects | Other users' objects |
|---|---|---|
| user | read + write | – |
| researcher | read + write | read, except `RESEARCHER_OWN_ONLY` |
| admin | read + write | read + write |

Researchers see only their own timeline segments and annotations (`RESEARCHER_OWN_ONLY`, decided 2026-10-30); this may be widened later.

Views resolve every ID taken from a request through `readable()` or `writable()`, so an object the user may not access behaves exactly like one that does not exist.

## Logging

`log_context.py`: correlation IDs on log records (ADR 0006 decision 4). Code that works on one video, plugin run or analyser job binds its IDs once:

```python
with log_context(video_id=video_id_hex, task_id=self.request.id):
    ...
```

and every record logged inside the block, from any module, ends in ` video_id=... task_id=...` (logfmt). The context is a contextvar, so it belongs to one thread (Celery's thread pool, gunicorn's gthread workers) and doesn't leak into other tasks or requests. A new thread starts without it; start the thread with `contextvars.copy_context().run` to keep the caller's IDs (see `cancellation_watcher`).

Events that carry their own fields are logged with `log_event()`:

```python
log_event(logger, "plugin_run.cancel", plugin_run_id=run_id, stage="queued", revoked=True)
```

The module is loaded by the `LOGGING` config (`ContextFormatter`) before the apps are ready, so it must not import Django models.

### Request IDs

`middleware.RequestIdMiddleware` binds a request ID to every log line of the request and returns it as `X-Request-ID`. The ID comes from the incoming `X-Request-ID` header when it looks like one, otherwise it is generated. Celery tasks enqueued during the request carry it on as a message header (`sportvid/celery.py`; a header, not an argument, so task signatures stay as they are and workers of an older release ignore it), so `grep request_id=<id>` finds an upload together with its conversion. Lines of a streamed response (SSE) are written after the middleware returns and don't carry it.

## Bounding boxes

`views/bounding_boxes.py`.

- Edits address a box by `bbox_id = "{frame_id}-{player_id}"`, derived on the fly rather than stored in the tracklet (`frame_id` is the dict key, `player_id` is `bbx[0]`). An edit whose `bbox_id` is not in the run's data (the frontend routed it to the wrong run, or the entry was already renamed / deleted) fails loudly instead of persisting an unchanged copy under a new `data_id`.
- `BoundingBoxesReplace` persists a client-computed full bboxes array (and freshly derived `meta_data`) as the new data of an `object_tracker` run. The frontend uses it once (`topViewStore.mergeTeamAssignment`) to bake a `team_clustering` merge into the tracker run: `team_clustering` writes its labels into its own plugin run and never touches the tracker's stored bboxes, so before, the merge only lived in the browser. Every edit through `BoundingBoxesChange` / `-Delete` then silently dropped it (their response is the tracker run's own un-merged data, which was written back over the merged copy), and the merge had to be redone on every page reload. Baking it in makes the tracker run carry the corrected team ids, so edits and reloads work on one consistent copy.

### Open TODOs

- `BoundingBoxesChange`: the new data is rebuilt entry by entry; find a more efficient way.
