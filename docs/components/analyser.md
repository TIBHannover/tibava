# Analyser (`analyser/`)

The gRPC server between the backend and Ray Serve: it runs plugin calls, caches their results and reports status and progress. Code: `analyser/src/analyser/server.py`.

## Cancellation

`abort_plugin` sets the run's `cancel_event` and, for a job still queued, cancels its future (status `ERROR`). For a running job it closes the dedicated analyser-to-Ray HTTP session that `run_plugin` created for it:

1. the blocked HTTP call to the Ray Serve deployment unblocks;
2. closing the connection also makes Ray Serve's own request cancellation kick in on the deployment side (`inference_ray/main.py`, `run_in_executor` + `CancelledError`, see [inference/serving.md](inference/serving.md#cancellation)); the worker thread notices `cancel_event` and returns;
3. the analyser-side plugin request returns;
4. `cancel_event` ends the backend's polling loop.

`cancel_events` / `sessions` and the worker's `process_args` hold the *same* objects (no deepcopy), so `abort_plugin` reaches what the worker thread sees.

## Open TODOs

- `AnalyserCacheWrapper._cache_key`: the result-cache key ignores the plugin config (`config={}` where the plugin's config belongs). Include it, or document that config changes need a `version` bump.
- `run_plugin`: check that `session.close()` interrupts in-flight requests quickly enough (the Ray HTTP call has a timeout, `inference_ray.plugin.PLUGIN_RUN_TIMEOUT`).
- `run_plugin`: clean up the `cancel_events` and `sessions` dicts periodically; they grow without bound in a long-running analyser.
