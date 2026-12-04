# SportVid guidelines

How to work on SportVid, split into **atomic guidelines**: each file covers one task or one area and can be read on its own. They are the single source. Claude Code reaches each one through a thin skill in `.claude/skills/sv-<name>/SKILL.md`, which only says when to use it and points here. To change a rule, edit the guideline, not the skill.

Paths are relative to the repo root; `backend/…/` is short for `backend/src/backend/`. Rules `T1`–`T19` are the adopted rules in [ARCHITECTURE.md](../../ARCHITECTURE.md) (Part B), and `ADR 000n` refers to [docs/adr/](../adr/). Open work is in [docs/todos/](../todos/README.md); check it before you start, since your task may already be described there.

Last checked against the code: `develop` @ `8d955be0` (2026-11-27).

## Start here

| Guideline | Use it when | Skill |
|---|---|---|
| [codebase-map.md](codebase-map.md) | You need to know what a folder, service or file is for | `sv-codebase-map` |
| [local-stack.md](local-stack.md) | Setting up or running the local Docker stack, logging in, the frontend dev server, local config | `sv-local-stack` |
| [restart-after-change.md](restart-after-change.md) | You changed code and need it to take effect | `sv-restart-after-change` |
| [branches-and-deploy.md](branches-and-deploy.md) | Branching, PRs, deploy branches, `manage.sh` on the servers | `sv-branches-and-deploy` |

## Backend

| Guideline | Use it when | Skill |
|---|---|---|
| [api-endpoint.md](api-endpoint.md) | Adding or changing an API view or route | `sv-api-endpoint` |
| [django-migration.md](django-migration.md) | Changing `models.py` (fields, choices) | `sv-django-migration` |
| [celery-task.md](celery-task.md) | Work that grows with video length, background or scheduled jobs | `sv-celery-task` |
| [live-events.md](live-events.md) | Pushing updates to the browser (SSE) | `sv-live-events` |
| [add-setting.md](add-setting.md) | A new configuration value | `sv-add-setting` |
| [management-command.md](management-command.md) | A one-off or admin script | `sv-management-command` |
| [logging.md](logging.md) | Writing log calls | `sv-logging` |
| [backend-tests.md](backend-tests.md) | Writing or running tests | `sv-backend-tests` |
| [debugging.md](debugging.md) | A plugin run hangs or fails, something behaves oddly locally | `sv-debugging` |

## Analysis plugins

| Guideline | Use it when | Skill |
|---|---|---|
| [add-plugin.md](add-plugin.md) | Adding an algorithm or model end to end (start here; it orders the four below) | `sv-add-plugin` |
| [plugin-data-type.md](plugin-data-type.md) | A plugin needs a new data type or proto enum value | `sv-plugin-data-type` |
| [ray-plugin.md](ray-plugin.md) | Writing or changing a Ray plugin and its deploy entries | `sv-ray-plugin` |
| [plugin-backend-task.md](plugin-backend-task.md) | The plugin's parameter serializer and backend task | `sv-plugin-backend-task` |
| [plugin-frontend.md](plugin-frontend.md) | The plugin's form, dialog and texts in the Vue app | `sv-plugin-frontend` |
| [model-checkpoints.md](model-checkpoints.md) | Adding, replacing or deploying model weights | `sv-model-checkpoints` |

## Before you finish

| Guideline | Use it when | Skill |
|---|---|---|
| [pr-checklist.md](pr-checklist.md) | Before opening a PR or calling a change done | `sv-pr-checklist` |
| [../todos/README.md](../todos/README.md) (Conventions) | Adding, closing or sweeping TODO items | `sv-todo-lists` |

## Writing a guideline

- One task or area per file. If a section is useful on its own, it is its own file; link instead of repeating.
- Layout: a one-line "use it when", **Rules** (what must hold), **Steps**, **Done when** (how to check), **Related**.
- Name real files, functions and commands, and check them against the code when you change the guideline. Update "Last checked" above after a full pass.
- A new guideline gets a skill: `.claude/skills/sv-<name>/SKILL.md` with a `description` that says when to use it, and a body that points here.

The old long-form tutorials (`docs/tutorials/`) were split into these files on 2026-11-27; the originals are in `docs/tutorials/superseded/`.
