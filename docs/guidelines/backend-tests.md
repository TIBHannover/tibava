# Backend tests

Use it when writing or running tests, or before calling a backend change done.

## Running

```sh
uv run --package backend --group dev pytest                    # whole suite, no containers needed
uv run --package backend --group dev pytest tests/authz -k timeline
```

The suite runs on SQLite with Valkey, the Celery broker and the data folders stubbed (`tests/settings.py`, `tests/conftest.py`, `tests/factories.py`). If `pytest` is missing from `.venv`, someone ran a bare `uv sync` at the root; the command above re-installs it. CI (`.github/workflows/tests.yml`) runs the same suite without the GPU packages, so **tests must not need torch**. Test inference code through torch-free modules (e.g. `inference_ray.plugins.tracker.relink`), or load a single file by path when its package imports torch, as `tests/plugins/test_sliced_player_detector.py` does with `detector/slicing.py`.

## Rules

- Every behaviour you change has a test; a bug fix comes with a test that failed before (T17, ADR 0006).
- **Before a refactor, pin current behaviour** in `tests/characterization/`. Those tests must pass on the old code first.
- **Every endpoint that takes an object ID** goes into `ENDPOINTS` in `tests/characterization/authz/endpoints.py`; the authz matrix (`tests/authz/test_object_access.py`) then calls it as owner, other user, researcher, admin and anonymous.
- One test per behaviour, named after the behaviour (`test_deleted_run_is_not_reinserted`), not after the function.
- Guard tests protect project-wide rules. Keep them green and extend their allowlists only on purpose: `tests/api/test_api_view.py` (every route uses `ApiView`), `tests/config/test_deploy_files.py` (deploy files and plugin catalogue agree), `tests/plugins/test_catalogue.py`, `tests/authz/test_model_checkpoints.py`.

## Where tests go

| Folder | For |
|---|---|
| `tests/api/` | Endpoint behaviour, the API wrapper |
| `tests/authz/`, `tests/characterization/authz/` | Access control |
| `tests/plugins/` | Serializers, plugin parameters, tasks with the analyser client stubbed, pure tracker/detector logic |
| `tests/jobs/` | Celery tasks, plugin run lifecycle, re-queue, HLS conversion |
| `tests/storage/` | Quotas, orphan cleanup |
| `tests/config/` | Settings, compose and deploy files, `manage.sh` |
| `tests/data/` | `packages/data` round trips, analyser uploads |
| `tests/observability/` | Log context, request IDs |
| `tests/e2e/` | End-to-end against the dev server. The real run is the manual `e2e_dev` workflow; only its offline unit tests (`test_run_e2e.py`) run with the suite |

## Done when

The full suite passes locally, the changed behaviour has a test, and new ID-taking endpoints are in `ENDPOINTS`.

## Related

[api-endpoint.md](api-endpoint.md), [plugin-backend-task.md](plugin-backend-task.md), [pr-checklist.md](pr-checklist.md).
