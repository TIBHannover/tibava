# Debugging

Use it when a plugin run hangs or fails, results look stale, or the local stack misbehaves.

## Tools

```sh
docker compose logs -f backend celery-io          # API and plugin-run logs
docker compose logs -f analyser inference_ray     # gRPC analyser and Ray Serve
docker compose exec backend bash                  # shell in a container
docker compose exec backend python3 backend/src/backend/manage.py shell   # Django shell
docker compose exec inference_ray ray status      # Ray cluster
docker compose exec inference_ray serve status    # Ray Serve applications
docker compose exec postgres psql -U postgres -d sportvid                 # local database
```

- Ray dashboard: `http://127.0.0.1:8265`, *Serve* tab. Every application should be `RUNNING`; runs of a plugin whose application failed to deploy fail, and `plugin/available` stops offering it.
- Log lines carry `request_id`, `video_id`, `plugin_run_id`, `job_id`, `task_id` as fields ([logging.md](logging.md)); grep for the ID across services.

## Symptoms

| Symptom | Look at |
|---|---|
| Run stays **QUEUED** | Is `celery-io` up and consuming (`docker compose logs celery-io`)? Valkey up? |
| Run stays **WAITING** | It waits for the video's HLS conversion (up to `HLS_CONVERSION_TIMEOUT`, then `video_conversion_timeout`) or for a tracker run it depends on (up to 30 min). Check `celery-gpu` for the conversion. |
| Run stays **RUNNING** | Follow the run ID: `celery-io` (task started?) → `analyser` (job reached Ray?) → `inference_ray` (plugin raised? GPU out of memory?). Runs end after `PLUGIN_RUN_TIMEOUT` (12 h). |
| Run is **UNKNOWN** | A worker restart interrupted it. `failure_reason.details.not_requeued` says why it wasn't re-queued (`interrupted_again`, `uploaded_files`, `has_results`, `too_old`, …). |
| Run is **ERROR** | `failure_reason` in the run (`plugin/run/list`) and the stack trace in `inference_ray` or `celery-io`. |
| **Old results** after a plugin change | The analyser cache key is plugin, inputs, parameters and `version`: bump `version=` ([ray-plugin.md](ray-plugin.md)). |
| Plugin not offered in the UI | `plugin/available`: one of its `ray_plugins` isn't deployed or not `RUNNING`. |
| Code change has no effect | Restart the right service ([restart-after-change.md](restart-after-change.md)). |
| `pytest` not found | A bare `uv sync` emptied `.venv`; use `uv run --package backend --group dev pytest`. |
| Video doesn't play | The browser lacks H.264/AAC (e.g. VS Code's built-in browser); use Firefox or Chrome. |

## Run a plugin without the UI

```sh
docker compose exec backend python3 backend/src/backend/manage.py run_plugins \
  --plugin calibration_static_dlt --video_ids <video-uuid> --parameters '{"calibration_id": "<uuid>"}' --dry_run
```

Synchronous inside the backend container; prints the result. `--dry_run` creates no `PluginRun`. The parameters go through the plugin's serializer (`PluginManager.run`), as from the UI: pass the request parameters (e.g. `request_parameters` of a run), not the expanded `parameters` stored with it.

## On the servers

`./manage.sh <env> logs <service>` and `./manage.sh <env> shell <service>` ([branches-and-deploy.md](branches-and-deploy.md)). The server database is shared by dev and prod: read-only unless you have a backup and agreement.

## Related

[logging.md](logging.md), [local-stack.md](local-stack.md).
