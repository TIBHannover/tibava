# PR checklist

Use it before opening a pull request or calling a change done. Each line links to the guideline that explains it.

## Every change

- [ ] Follows the rules in `ARCHITECTURE.md` Part B; in particular `ApiView` and owner-scoped lookups for every ID (T1/T2, [api-endpoint.md](api-endpoint.md)), slow work in Celery with an enforced limit (T9/T12, [celery-task.md](celery-task.md)), no hard-coded hosts, paths or credentials (T5, [add-setting.md](add-setting.md)).
- [ ] Tests pass (`uv run --package backend --group dev pytest`), and the changed behaviour has a test; new ID-taking endpoints are in `ENDPOINTS` ([backend-tests.md](backend-tests.md)).
- [ ] Model changes come with their migration; `makemigrations backend --check` reports no changes ([django-migration.md](django-migration.md)).
- [ ] Dependencies added with `uv add` / `npm install`, lockfiles committed.
- [ ] No `print()`, no ERROR logs for non-errors, IDs as log fields ([logging.md](logging.md)).
- [ ] No secrets in the diff.
- [ ] Frontend: only trivial edits, both locale files ([plugin-frontend.md](plugin-frontend.md)).
- [ ] Every new `TODO` comment has a line in `docs/todos/`; finished items are moved to "Done" with the commit hash ([docs/todos/README.md](../todos/README.md)).
- [ ] Server steps the deploy needs (migrate, folders, env values, checkpoints) are in docs/todos/INFRA.md under "When … is deployed" ([branches-and-deploy.md](branches-and-deploy.md)).
- [ ] A guideline or ARCHITECTURE.md that describes what you changed is updated.

## Plugins, in addition

- [ ] One name in every layer; `ray_plugins` lists every Ray plugin the task calls ([add-plugin.md](add-plugin.md)).
- [ ] The Ray application is in all four deploy files; `tests/config/test_deploy_files.py` passes ([ray-plugin.md](ray-plugin.md)).
- [ ] `version` bumped if the logic changed.
- [ ] `requires`/`provides` use existing types, or the new type comes with its enum value, regenerated stubs and (if stored) a `PluginRunResult` type plus migration ([plugin-data-type.md](plugin-data-type.md)).
- [ ] A serializer validates the parameters, its defaults match `default_parameters`, and new ID parameters are in `PARAMETER_REFERENCES` ([plugin-backend-task.md](plugin-backend-task.md)).
- [ ] Weights only through presets and `checked_model_path`; `config/models.sha256` and the README list updated ([model-checkpoints.md](model-checkpoints.md)).
- [ ] Progress reported from long loops.
- [ ] A new feature has its output schema in the PR description (T18).
