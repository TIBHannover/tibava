# Add a setting

Use it when code needs a configurable value: a limit, a timeout, a path, a host, a feature switch.

## Rules

- **T5:** no hard-coded hosts, URLs, paths or credentials in code. Read values through `django.conf.settings`.
- One settings file for every environment (`backend/…/sportvid/settings.py`, ADR 0002). `ENVIRONMENT` (`local`/`dev`/`prod`) selects the behaviour; servers fail closed on insecure values.
- Credentials come from the environment or the server's settings secret, never from the repo (T4, ADR 0009).
- Defaults must be safe for the servers; local conveniences go behind `ENVIRONMENT == "local"`.

## Steps

1. Add the setting with a default in `settings.py`, read from the environment if operators should set it: `MY_LIMIT = int(os.getenv("MY_LIMIT", "3600"))`. Add a `config_lut` entry if it should also be overridable through the JSON settings secret.
2. Add the local value to `.env` (compose variables) or `config/backend.json` (settings secret), and pass env variables to the services that need them in all four compose files.
3. Note the server value in [docs/todos/INFRA.md](../todos/INFRA.md) under the next "When … is deployed" section, so `/opt/deploy/.env.<env>` or the server secret gets it.
4. Test both the default and an override (`tests/config/test_settings_local.py`, `test_settings_servers.py` show the pattern).

## Done when

The value is read from `settings`, the local stack runs with the default, the server note is in INFRA.md, and a test covers it.

## Related

[local-stack.md](local-stack.md), [branches-and-deploy.md](branches-and-deploy.md).
