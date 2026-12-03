# Django migration

Use it when changing `backend/…/backend/models.py`: a field, a `choices` list (e.g. a new `PluginRunResult.TYPE_*`), an index or a model.

## Rules

- Schema changes go through migrations only (T14). Generate them, don't hand-write them, and commit them with the model change.
- Number after the latest migration (`0072_pluginrun_requeue` at the time of writing). Never edit `0001_initial_squashed_…` or anything in `migrations/squashed/`.
- A changed `choices` list also needs a migration.
- A migration must work on a database with real data: give new non-null fields a default, and write a data migration if existing rows need values.
- Migrations don't run on deploy. Every release with a migration needs `./manage.sh <env> migrate` right after the deploy; note it in [docs/todos/INFRA.md](../todos/INFRA.md) under "When … is deployed".

## Steps

1. Edit `models.py`. If the field belongs in API responses, add it to the model's `to_dict()`.
2. Generate and apply inside the container, so the real settings are used:
   ```sh
   docker compose exec backend python3 backend/src/backend/manage.py makemigrations backend
   docker compose exec backend python3 backend/src/backend/manage.py migrate
   ```
3. Read the new file in `backend/…/backend/migrations/`: right number, only your change.
4. Restart `backend celery-io celery-gpu celery-beat` ([restart-after-change.md](restart-after-change.md)).
5. Add a test that uses the new field; the test suite builds its database from the migrations.

## Done when

`docker compose exec backend python3 backend/src/backend/manage.py makemigrations backend --check --dry-run` prints "No changes detected", the migration is committed, and the deploy note is in INFRA.md.

## Related

[api-endpoint.md](api-endpoint.md), [branches-and-deploy.md](branches-and-deploy.md). Squashing `0047`–`0072` is open in docs/todos/BACKEND.md.
