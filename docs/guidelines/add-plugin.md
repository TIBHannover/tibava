# Add an analysis plugin

Use it when adding a new algorithm or model end to end. This guideline is the plan and the order; each step has its own guideline.

## How a plugin runs

```
Frontend             Backend (Django + Celery)          Analyser (gRPC)        Inference (Ray Serve)
usePluginParams.js   serializers/<name>.py              server.py              plugins/<name>.py
ModalPluginRun.vue   tasks/<name>.py  ── gRPC ─────────► cache + forward ─HTTP─► deploy*.yml (4 files)
locales/{en,de}      PluginRunResult / Timeline rows                           packages/data types
```

1. The UI posts `plugin/run/new` with the plugin name, video ID and parameters.
2. The backend checks the plugin is available (all its Ray plugins are deployed, `plugin_catalogue.py`), validates the parameters with the plugin's serializer, creates a `PluginRun` (storing the submitted `request_parameters` and the validated `parameters`) and enqueues `run_plugin` on the `io` queue.
3. The worker calls the backend **task**, which uploads inputs to the analyser and asks it to run one or more **Ray plugins**.
4. The analyser checks its result cache, then POSTs to the Ray route `/<name>`. The plugin's `call()` writes outputs through the `DataManager` and reports progress through Valkey.
5. The task downloads outputs and creates `PluginRunResult` (and usually `Timeline`) rows. The UI updates through the live event when the run reaches `DONE`.

## Rules

- **One snake_case name in every layer:** `@AnalyserPluginManager.export`, the deploy entries (`name`, `route_prefix`, `args.model`), `@PluginManager.export_serializer`, `@PluginManager.export_plugin`, `ray_plugins`, the frontend `plugin="…"`, the locale keys.
- **T10:** models are reached only through task → analyser → Ray.
- **T11:** a plugin is offered only when every layer exists and its Ray application is deployed; tests enforce that deploy files and backend tasks agree.
- **T15:** checkpoints come from a server-side allowlist; provenance is recorded per run ([model-checkpoints.md](model-checkpoints.md)).
- **T18:** a new feature needs a typed output and a written output schema (in the PR description).
- Reuse before you add: existing data types, converter plugins instead of one plugin that handles every format.

## Plan first

Write this down (PR description for a new feature):

| Question | Example (`scalar_moving_average`) |
|---|---|
| Name | `scalar_moving_average` |
| Inputs and data types | `input`: `ScalarData` from an existing timeline |
| Outputs and data types | `output`: `ScalarData` |
| Parameters, defaults, ranges | `window`: int, default 5, 1–501 |
| CPU or GPU, runtime, memory | CPU, milliseconds |
| Model weights | none (otherwise a preset under `/models`) |
| How the user sees the result | a new scalar timeline |
| Closest existing plugin to copy | `invert_scalar` (backend task and Ray plugin; kept but not deployed) |

## Order

1. Data type, only if none fits → [plugin-data-type.md](plugin-data-type.md)
2. Ray plugin and its entries in all four deploy files → [ray-plugin.md](ray-plugin.md)
3. Model weights, if any → [model-checkpoints.md](model-checkpoints.md)
4. Serializer and backend task → [plugin-backend-task.md](plugin-backend-task.md)
5. Form, dialog and texts → [plugin-frontend.md](plugin-frontend.md) (frontend changes are restricted for now; read its rule first)
6. Restart `inference_ray`, then `analyser`, then `backend celery-io celery-gpu`, and try it end to end (below).

## Try it end to end

1. The Ray application is `RUNNING` (dashboard `http://127.0.0.1:8265`, *Serve*, or `docker compose exec inference_ray serve status`), and `plugin/available` lists the plugin.
2. Run it from the UI on a short video while watching `docker compose logs -f celery-io analyser inference_ray`. Without the UI: `manage.py run_plugins --plugin <name> --video_ids <uuid> --parameters '{…}' --dry_run` (synchronous, prints the result, skips parameter validation).
3. The failure paths: invalid parameters answer 400; an exception in `call()` turns the run into ERROR with a `failure_reason` and a stack trace in the `inference_ray` log.

## Done when

Every box in the plugin part of [pr-checklist.md](pr-checklist.md) is ticked.

## Related

[restart-after-change.md](restart-after-change.md), [debugging.md](debugging.md).
