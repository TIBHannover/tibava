# 0005 — API conventions and layering

- Status: accepted
- Date: 2026-10-23
- Rules: T8, T13, T19 (`ARCHITECTURE.md` Part B)
- Implementation (checked 2026-10-30 on `develop` @ `48960b6` plus `274bdf5` on `refactoring`): **partial.** 1 holds. 2: every error gets its status code from its type (`backend/utils/api.py` `ERROR_STATUS`); `limit`/`offset` on growing lists is open. 3: done, `ApiView`/`api_function` handle JSON, login and error mapping for every API view. 4: no service modules yet. 5: plugin forms are still defined twice (`ModalPlugin.vue`), and the stores still read errors from `res.data` through the transition interceptor (Consequences). Open work: `docs/todos/BACKEND.md`, `FRONTEND.md`.

## Context

Views hold domain logic: bbox metadata rebuild, segment merge/split, export building. They copy-paste JSON parsing in about 50 handlers. 241 of 317 error responses return HTTP 200, and an unauthenticated request gets 500, 401, 403 or 200 depending on the view. On the frontend, all HTTP already goes through Pinia stores and one axios instance, but plugin forms are defined twice (`usePluginParams.js` and `ModalPlugin.vue`).

## Decision

1. The RPC-style `/<resource>/<verb>` routes stay.
2. Errors use real status codes: 400 validation, 401 unauthenticated, 403 forbidden, 404 not found, 500 server error. The body is `{"status": "error", "type": "<snake_case>"}`; success is `{"status": "ok", ...}`. List endpoints that can grow accept `limit`/`offset`.
3. One shared decorator handles JSON parsing, authentication and error mapping.
4. Views parse, authorize and delegate. Domain logic lives in per-domain service modules that tests can call without HTTP.
5. The frontend reaches the API only through Pinia stores using the shared axios instance. Each plugin form has exactly one definition.

## Consequences

- Moving to real status codes changes client behaviour: axios rejects non-2xx. Stores must accept both shapes during the transition, and the change rolls out per resource. *(Done differently on 2026-10-30: the backend switched every resource at once and marks errors that used to be HTTP 200 with `X-Legacy-Error-Status`; one axios interceptor resolves those, so the stores see the old shape until each one is migrated.)*
