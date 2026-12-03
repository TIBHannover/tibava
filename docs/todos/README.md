# Open work (TODO lists)

These lists are where the project's open work is tracked. Each file covers one area:

| File | Covers |
|---|---|
| [BACKEND.md](BACKEND.md) | Django API (`backend/`), Celery tasks, auth, the data model, backend ↔ analyser data transfer |
| [FRONTEND.md](FRONTEND.md) | Vue app (`frontend/`) |
| [INFERENCE.md](INFERENCE.md) | gRPC analyser (`analyser/`), Ray Serve plugins (`inference_ray/`), shared packages (`packages/`) |
| [INFRA.md](INFRA.md) | Docker, deployment, servers, CI, logging and monitoring, repo hygiene |
| [PIPELINE.md](PIPELINE.md) | Research roadmap for the analysis pipeline (stages 1–5) |

## Status (2026-12-03)

- `develop` is at `e32ca7a7` (2026-12-03), after merging `chore/ruff-stage2` (`653cc3aa`: Ruff's unused-import, unused-variable and bare-except rules) and `chore/track-claude-and-docs` (`e32ca7a7`) directly, without PRs. Before that, PR #50 (tier-1 fixes) was merged first (`61b25426`). Upload extension check `7703ea39`, `ValkeyCache.delete` `a3a0c99c`, analyser failure reasons `1b038fa1`, result cache keyed on model content `657cd360`, plugin version guard `bc2d72c0`, Ruff in CI `1ff1d803`. Not deployed anywhere yet (INFRA.md › When `develop` @ `61b25426` is deployed). Just before, a convex-hull play-area commit (`f0548c42`) was added and reverted (`468a347d`). Then PR #51 (`cleanup/comments`, comments and docs only, no deploy steps) was merged (`e6532fbb`).
- On 2026-11-27 `develop` was at `8d955be0` (2026-11-24). Since the 2026-11-17 sweep it took `cleanup/plugins` (`75fc36ec`), `feature/sahi-player-crossing-relink` (committed as `7d33cb1b`, with `fix/improve_ball_tracker` `2d4b2219`; merge `f3ff9d78`, 2026-11-19), Henrik's E2E test against dev (`c1e00c88`, `dccbe7e5`, `1769725f`) and `fix/detector-fp16-defaults` (`9bb11357`: every detector preset in FP16 on CUDA).
- **dev** runs `develop` @ `f3ff9d78` (`deploy-dev` @ `121bb325`, 2026-11-19): job reliability, plugin cleanup and SAHI are deployed there. Not yet the FP16 fix and the E2E commits (the E2E workflow runs from `develop` anyway). The dev deploy steps were done on 2026-11-27 (INFRA.md › Done); the same steps for prod are open.
- **prod** still runs `develop` @ `0635f1f1` (2026-11-06) plus Henrik's server-only commits (restart policies 2026-11-16, proxy on nginx 1.30.7 2026-11-19). Deploy steps: INFRA.md › When `develop` @ `549e9560` / `cleanup/plugins` / `feature/sahi-player-crossing-relink` is deployed.
- New since 2026-11-17: the proxy build files now match on all three branches (INFRA.md › Done).
- The largest other open topics: exports as Celery tasks with golden files (T9/T17), health checks and alerting (T7), migrations in the deploy pipeline, Ray's unbounded logs in `/tmp/ray`, and cancellation inside Ray (T12). Frontend work (one plugin-form definition T19, the "Restart" button, translations) waits: the frontend is only changed for trivial edits (FRONTEND.md).
- 2026-11-13: all five lists were checked against `develop` @ `79ec88e1` plus `fix/job-reliability`: every line anchor was verified by script, done and vanished items were moved or removed. INFERENCE.md › ReID lost four items whose code comments disappeared in the tracker rework; they were not re-tested.
- 2026-11-17 (second sweep, `develop` @ `549e9560`): all line links re-checked by script, five moved anchors fixed; 57 TODO/FIXME comments in the code, one new (`utils/lens.py:62`, now in INFERENCE.md). Plugin inventory and cleanup plan added; frontend parts of backend items moved to FRONTEND.md.
- 2026-11-17: the "Done" sections' commit hashes now point at `develop`. Fifteen of them named the audit branch's commits from before the rebase onto `develop`; they were replaced by their `develop` equivalents (same subject). Calibration UI items from the lens-correction spec (FRONTEND.md › Calibration) and ReID review items (INFERENCE.md › ReID) were added.
- 2026-11-27 (third sweep, `develop` @ `8d955be0`): merge and deploy state updated in every list and plan; seven line anchors shifted by the SAHI and FP16 commits were fixed (INFERENCE.md); 51 TODO/FIXME comments in the code, all linked, none new (those that disappeared went with the plugin cleanup, `75fc36ec`); added the nginx item (INFRA.md), the FP16 and E2E entries (INFERENCE.md, INFRA.md, BACKEND.md › Tests); `print()` count updated. The test count (961) was not re-checked: the local `.venv` has no pytest.
- 2026-12-01 (branch `cleanup/comments`, rebased onto `61b25426` and merged into `develop` as PR #51, `e6532fbb`, on 2026-12-03): long comments and docstrings moved out of the code into `docs/components/` (tracked), commented-out code deleted, and every `TODO`/`FIXME` comment moved to the component documents' **Open TODOs**. The `code` items here now link those documents instead of line anchors; 6 other line anchors shifted and were fixed (four links in the requeue plan, `plugin_manager.py:356/76/228` and `docker-compose.dev.yml:292`, already pointed at the wrong lines and were fixed too). FRONTEND.md › `main.js` dead block: done.
- 2026-12-03 (`develop` @ `61b25426`): PR #50's finished items moved to Done (BACKEND.md: upload extension check, analyser failure reasons, Ruff; INFERENCE.md: `ValkeyCache.delete`, plugin error reporting, model-aware result cache, version-bump guard). The Ruff item stays open for the remaining rules and the hook. New: deploy steps for `61b25426` (INFRA.md), texts for the `analyser_*` failure reasons (FRONTEND.md). Guidelines `ray-plugin.md`, `model-checkpoints.md` and `plugin-data-type.md` updated.
- 2026-12-03: these lists, `docs/guidelines/`, `docs/adr/` and `.claude/` (skills, Ruff hook) are tracked in git (`7066f1bb`, `2af6ad5b`, merged as `e32ca7a7`); personal Claude Code settings stay in the ignored `.claude/settings.local.json`. `ARCHITECTURE.md` and `ALIGNMENT_REPORT.md` stay local.

## Conventions

- One checkbox per task. Open items stay in their topic section. When an item is done, move it as a one-line `[x]` entry with its commit hash to the "Done" section at the end of the file. Use the hash on `develop`; for work not merged yet, name the branch next to the hash. Delete those entries after the next release note.
- Every item says where it came from:
  - `code`: open work that concerns a specific place in the code. Since 2026-12-01 the code has no `TODO`/`FIXME` comments: each such item is listed in the **Open TODOs** section of the component's document in `docs/components/` (tracked in git, so everyone sees it), naming the file and function. The tag names the file and links that document. When the task is done, delete the entry there and move the item here to "Done".
  - `audit Bn/Vn/Dn/Sn/Un`: a finding of the 2026-10-23 platform alignment audit. The audit report itself (`ALIGNMENT_REPORT.md`) is not kept on this branch; every finding that is still open is listed here with its ID. 🔴 marks deployment blockers.
  - No tag: added by hand, e.g. found while fixing something else.
- Rules referenced as `T1`–`T19` are the adopted target rules in `ARCHITECTURE.md` (Part B), which also shows each rule's status; `ADR 000n` refers to `docs/adr/`.
- TODO comments in the code are fine while you work, but before you merge to `develop` move them to the component's **Open TODOs** in `docs/components/` and add a matching line here. Long explanations go to `docs/components/` too; see its README for what stays in code.

Last full sweep of the code: 2026-12-01 (branch `cleanup/comments` on `develop` @ `7283c175`, merged as PR #51, `e6532fbb`, on 2026-12-03). The 51 TODO/FIXME comments outside `inference_ray/third_party/` were moved to `docs/components/` and removed from the code; the remaining line anchors were re-checked by script.

Plans for larger items live next to the lists: [backend/plugin-run-requeue.md](backend/plugin-run-requeue.md), [inference/plugin-cleanup.md](inference/plugin-cleanup.md).
