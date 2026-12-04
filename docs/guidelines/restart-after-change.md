# Restart after a change

Use it when you changed code or config and need the running local stack to pick it up.

## Rules

- Source folders are bind-mounted, so code changes need **no image rebuild**, but gunicorn, Celery, the analyser and Ray **do not hot-reload**. Restart the services that import what you changed.
- Rebuild only for Dockerfiles, compose files and dependencies.

## What to run

| You changed | Run |
|---|---|
| Views, URLs, serializers, `settings.py` | `docker compose restart backend` |
| Celery tasks, or anything they import (`plugin_manager.py`, `models.py`, `utils/`) | `docker compose restart backend celery-io celery-gpu celery-beat` |
| `models.py` fields or choices | Migration first ([django-migration.md](django-migration.md)), then the row above |
| `analyser/` | `docker compose restart analyser` |
| A Ray plugin or a `deploy*.yml` | `docker compose restart inference_ray` (about a minute). Added a plugin, or changed `requires`/`provides`/`version`: also restart `analyser`. |
| `packages/*` (data types, utils) | `docker compose restart backend celery-io celery-gpu celery-beat analyser inference_ray` |
| `analyser.proto` | Regenerate the stubs ([plugin-data-type.md](plugin-data-type.md)), then as for `packages/*` |
| A Python dependency | `uv add --package <backend\|analyser\|inference_ray\|data\|utils\|interface> <dep>`, commit `pyproject.toml` + `uv.lock`, then `docker compose up -d --build <services>` |
| A frontend dependency | `docker compose exec frontend npm install <pkg>`, commit `package.json` + `package-lock.json` |
| Frontend source | Nothing with `npm run serve`; otherwise `npm run build` |
| A Dockerfile or compose file | `docker compose up -d --build --force-recreate <service>` |

For a whole plugin (all layers), restart in this order: `inference_ray`, then `analyser`, then `backend celery-io celery-gpu`.

## Done when

The service logs show the restart (`docker compose logs --tail 20 <service>`) and the change is visible. For Ray: the application is `RUNNING` in the dashboard.

## Related

[local-stack.md](local-stack.md), [debugging.md](debugging.md).
