# Management command

Use it for one-off, maintenance or admin scripts that run against the backend's database and data.

## Rules

- A `BaseCommand` subclass in `backend/…/backend/management/commands/<name>.py`; the file name is the command name.
- Read-only by default. Anything that changes or deletes data needs an explicit flag (`--apply`, `--delete`) and prints what it would do without it, as `recompute_storage_usage --apply` and `cleanup_orphans --delete` do.
- Go through the same functions the API and tasks use (e.g. `backend/cleanup.py`), so the command doesn't grow its own rules.
- No credentials as arguments; prompt with `getpass` (see `user_add`).

## Steps

1. Write the command and test it (call it with `django.core.management.call_command` in a test).
2. Run it locally: `docker compose exec backend python3 backend/src/backend/manage.py <name> [args]`.
3. On a server: `./manage.sh <env> shell backend`, then `python3 backend/src/backend/manage.py <name>`.

Existing commands: `user_add [--role]`, `video_add`, `run_plugins` (synchronous run, `--dry_run`), `video_export`, `user_change_limits`, `reconcile_plugin_runs` (runs at backend start), `recompute_storage_usage [--apply]`, `cleanup_orphans [--delete] [--store …]`, `import_lens_profiles`, `ensure_dev_admin` (local only), plus older data-migration helpers (`update_data`, `user_migrate`, `video_convert_folder_struct`).

## Done when

The command has a test, its destructive part sits behind a flag, and it is listed above.

## Related

[celery-task.md](celery-task.md) (for something that should run on a schedule instead).
