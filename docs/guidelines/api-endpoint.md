# API endpoint

Use it when adding or changing a Django API view or route.

## Rules

- **T1 — one wrapper.** Every view subclasses `ApiView` (`backend/…/backend/utils/api.py`); function views use `@api_function`. The wrapper does the login check (401), parses the JSON body into `request.data` (400 `wrong_request_body`), turns uncaught exceptions into 500 `internal_error`, and gives every error its status code. No inline `is_authenticated` checks, no own `json.loads(request.body)`. A guard test fails for routes that bypass it.
- **T2 — every ID through `permissions.py`.** Resolve objects with `readable(Model, request.user)` (GET/listing) or `writable(Model, request.user)` (create, change, delete), never `Model.objects.get(id=…)`. A denied object answers like a missing one (404 `not_exist`). A new model needs an `OWNER_PATHS` entry (lookup path to its owner).
- **T13 — real status codes.** Errors are `{"status": "error", "type": "<snake_case>"}`; use `error_response("<type>")`. A new type gets its status in `ERROR_STATUS`. New views set `legacy_errors = False`; older views still mark some errors with `X-Legacy-Error-Status` for the frontend; don't copy that.
- **T8 — thin views.** Logic beyond a few lines goes into a function outside the view, so it can be tested without HTTP.
- **T9 — nothing slow in the request.** Work that grows with video length is a Celery task; the view enqueues it and returns an ID ([celery-task.md](celery-task.md)).
- Routes follow `<resource>/<verb>`; gunicorn is mounted at `/api`.

| role | own objects | other users' objects |
|---|---|---|
| user | read + write | – |
| researcher | read + write | read (except the `RESEARCHER_OWN_ONLY` models: timeline segments, segment annotations, annotations, annotation categories, annotation shortcuts) |
| admin | read + write | read + write |

## Steps

1. **View** in `backend/…/backend/views/<resource>.py` (example: a hypothetical `video/notes/update`):

   ```python
   from django.http import JsonResponse

   from backend.models import Video
   from backend.permissions import writable
   from backend.utils.api import ApiView, error_response


   class VideoNotesUpdate(ApiView):
       legacy_errors = False

       def post(self, request):
           notes = request.data.get("notes")
           if not isinstance(notes, str):
               return error_response("wrong_request_body")

           video = writable(Video, request.user).filter(id=request.data.get("video_id")).first()
           if video is None:
               return error_response("not_exist")

           video.notes = notes
           video.save(update_fields=["notes"])  # post_save publishes the live update
           return JsonResponse({"status": "ok", "entry": video.to_dict()})
   ```

   Upload/form views set `json_body = False` and read `request.POST`/`request.FILES`; boolean query flags use `query_flag(request, "<name>")`. A public view (rare) sets `public = True`.
2. **Export and route.** The module is imported in `views/__init__.py` (`from .<resource> import *`); add the route in `backend/…/backend/urls.py` next to its resource:
   ```python
   path("video/notes/update", views.VideoNotesUpdate.as_view(), name="video_notes_update"),
   ```
3. **Model change?** See [django-migration.md](django-migration.md).
4. **Frontend:** call the endpoint from the resource's Pinia store (`frontend/src/stores/<resource>.js`), never from a component (T19). Mind the frontend rule in [plugin-frontend.md](plugin-frontend.md): only trivial frontend edits for now.
5. **Tests:** an endpoint that takes an object ID goes into `ENDPOINTS` in `tests/characterization/authz/endpoints.py`; the authz matrix then checks owner, other user, researcher, admin and anonymous. Add a behaviour test under `tests/api/` ([backend-tests.md](backend-tests.md)).
6. Restart `backend` ([restart-after-change.md](restart-after-change.md)).

## Done when

`pytest tests/api tests/authz tests/characterization/authz` passes, the new route answers 401 without login and 404 for another user's object, and error responses carry a non-200 status.

## Related

[live-events.md](live-events.md), [backend-tests.md](backend-tests.md), ADR 0001 (authorization), ADR 0005 (API conventions).
