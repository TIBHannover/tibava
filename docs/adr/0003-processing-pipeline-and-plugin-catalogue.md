# 0003 — Processing pipeline and plugin catalogue

- Status: accepted
- Date: 2026-10-23
- Rules: T9, T10, T11, T12, T18 (`ARCHITECTURE.md` Part B)
- Implementation (checked 2026-10-30 on `develop` @ `48960b6`): **partial.** 2 and 5 hold. 1: exports still run in the request (`views/video_export.py`). 3: only runnable plugins are offered and accepted (`plugin/available`), but `ModalPlugin.vue` still hard-codes its catalogue and 14 backend plugins wait for a deploy-or-retire decision. 4: Ray HTTP timeouts, `PLUGIN_RUN_TIMEOUT` and crash-safe reconciliation are done; `run_plugin` and `cleanup_upload_orphans` have no `time_limit`, and the threads pool ignores the HLS one. Open work: `docs/todos/BACKEND.md`, `FRONTEND.md`, `INFERENCE.md`.

## Context

Inference already flows only through backend task → analyser (gRPC) → Ray Serve, and HLS conversion and plugins run in Celery. Exports, however, are built synchronously in the request. 14 of 23 backend plugins call Ray apps missing from both deploy files, and the batch-plugin modal hard-codes 30 plugins, 10 of which have no backend. Analyser→Ray HTTP calls and `run_plugin` have no time limits. `AppConfig.ready()` can crash on non-plugin Celery tasks.

## Decision

1. Work that scales with video length (decoding, inference, conversion, exports) runs as a Celery task. Handlers enqueue it and return an id.
2. Models are reached only through task → analyser → Ray. Views and the frontend never call the analyser or Ray directly.
3. The backend `plugin/list` is the single source of runnable plugins. A plugin is listed only if its backend task is registered and every Ray plugin it calls has an application in both `deploy.yml` and `deploy.cuda.yml`. The UI renders from that list.
4. Jobs are retry-safe and bounded. Every Celery task has a `time_limit`, analyser→Ray HTTP has a timeout, and startup reconciliation never raises.
5. New analysis features (pose estimation, event/action detection, camera-motion classification, …) are plugins with a typed output in `packages/data` and a written output schema.

## Consequences

- Undeployed Ray plugins are either deployed or removed, case by case.
- `ModalPlugin.vue`'s hard-coded catalogue is retired.
- Feature branches need a short spec (plugin name, I/O data types, output schema, UI surface) before implementation.
