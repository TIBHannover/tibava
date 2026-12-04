# 0001 — Authorization and request security

- Status: accepted
- Date: 2026-10-23
- Rules: T1, T2, T3 (`ARCHITECTURE.md` Part B)
- Implementation (checked 2026-10-30 on `develop` @ `48960b6` plus `274bdf5` on `refactoring`): **done.** 1: one shared check in `backend/utils/api.py` (`ApiView`, `api_function`), guarded by `tests/api/test_api_view.py`. 2: `backend/permissions.py` `readable()`/`writable()`; denied objects answer 404. 3: no view compares role strings. 4: CSRF on.

## Context

Each view does its own authentication and ownership checks. Five handlers have no authentication. About 37 resolve request IDs without an owner check. The admin branches of `user_update` and `user_delete` don't check the caller's role. `CsrfViewMiddleware` is off on `develop` but on in `deploy-dev`. The servers' nginx basic auth is currently the only barrier.

## Decision

1. Default-deny authentication. Every endpoint except `user/login`, `user/register`, `user/csrf` and `healthy` requires an authenticated user. The check is enforced by one shared decorator or mixin, not by inline checks.
2. Object-level authorization goes through one helper. Any ID taken from a request is resolved through an owner-scoped queryset (`owned_or_404(Model, id, user)` plus a per-model owner path such as `video__owner`).
3. Role privileges (`admin`, `researcher`) are defined once, in a `permissions` module. Views ask that module and never compare role strings inline.
4. `CsrfViewMiddleware` is enabled on every branch. The SPA keeps sending `X-CSRFToken`.

## Consequences

- An authorization test matrix (anonymous / owner / other user / admin) is required before and after the change. It is the first refactoring slice. *(Done: `tests/authz/`, `tests/characterization/authz/`.)*
- Researcher write permissions and media access (`/media` served without a per-user check) are still open questions. Settle them in a follow-up ADR. *(Settled: media by [0007](0007-media-served-by-unguessable-urls.md); researchers read everything and write only their own objects, as defined in `backend/permissions.py`. Decided 2026-10-30: for now researchers read only their own timeline segments and annotations (`RESEARCHER_OWN_ONLY` in `backend/permissions.py`), which may be widened later; admins may delete other users' plugin runs.)*
