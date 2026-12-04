# Ray Serve plugin runtime (`inference_ray/main.py`, `plugin.py`)

How a plugin call runs inside Ray Serve and how progress and cancellation reach it. Code: `inference_ray/src/inference_ray/`.

## Cancellation

`main.py`: the Ray deployment runs the blocking plugin call asynchronously in a bounded executor, so plugins can cooperate with `cancel_event`.

When the analyser closes its HTTP connection, Ray Serve detects the request cancellation and the request handler stops waiting for the plugin result. It does **not** stop the executor thread: the plugin call keeps running unless the plugin has its own cancellation mechanism. See https://docs.ray.io/en/latest/serve/http-guide.html#request-cancellation.

`plugin.py`, the HTTP call to Ray uses an injected `session` (a `requests.Session`) when given. That session is what `abort_plugin()` in `analyser/server.py` closes from another thread to force the call to unblock. Callers that don't need this (e.g. the CLI client) fall back to the plain `requests` module, which behaves the same for a single call.

## Progress

`plugin.py`, `ValkeyProgressCallback`: publishes plugin progress to the shared valkey channel keyed by `job_id`, so the analyser's `GetPluginStatus` can report it back to the backend (`utils.progress_channel`). Throttled on the value delta so a per-frame callback on a long video doesn't hammer valkey; 1.0 is always flushed.

## Open TODOs

- `plugin.py` › `AnalyserPluginManager.__call__`: long-running plugin implementations should check `cancel_event` periodically to exit early (the HTTP call itself has a timeout, `PLUGIN_RUN_TIMEOUT`). See also the analyser's TODOs in [analyser.md](../analyser.md).
- `plugin.py` › `AnalyserPluginManager.plugin_status`: it polls Ray's application API and may not belong in `AnalyserPluginManager`. Decide where it lives and give the request a timeout.
