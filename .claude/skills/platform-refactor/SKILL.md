---
name: platform-refactor
description: Refactor or optimize legacy code in the SportVid production web platform (backend, frontend, video/ML processing pipelines) without breaking users, data or deployments. Use when asked to refactor, clean up, modernize, restructure, speed up, remove legacy code or upgrade dependencies in the SportVid codebase.
allowed-tools: Read Grep Glob Bash(git status *) Bash(git diff *) Bash(git log *)
---

# Production-safe refactoring for SportVid

Goal: legacy code becomes maintainable and ready to deploy, while users, stored data,
running jobs and integrations see no difference unless a change is explicitly agreed.
The codebase has little or no test coverage, so each refactor first builds the safety
net it needs. The tests written here are the start of the real test suite, not
throwaway scaffolding.

Target: $ARGUMENTS
If no target is given, ask what to refactor. Never refactor "the whole codebase" in one
go; propose a slice instead.

## 0. Orient (read-only)

- Read CLAUDE.md, ARCHITECTURE.md / ADRs if present, README, docker-compose / deployment
  manifests, CI config, `.env.example`.
- Identify the stack and the components touched: API, frontend, auth, database, object
  storage (videos, frames, results), job queue and workers, ML inference services, and
  external integrations.
- Map what depends on the target: callers, routes, background jobs, scheduled tasks,
  frontend calls, scripts, other services. Grep for string references too (route names,
  task names, settings keys, storage paths), because legacy code often dispatches
  dynamically.
- `git status` must be clean. Work on a branch `refactor/<topic>`.
- Write a short plan: scope, what stays untouched, risk level (low / medium / high), and
  how the change will be deployed. Wait for approval if risk is medium or high.
- If anything remains unclear, ask me a question via the `AskUserQuestion` tool.

## 1. Build the safety net first (characterization tests)

Before the first edit, pin the current behaviour, including behaviour that looks wrong.
Use the repo's test framework. If there is none, propose the standard one for the stack
(e.g. pytest, Vitest/Jest, Playwright) and set it up minimally, in its own commit.

Test at the outermost seam that covers the target:

- **HTTP/API**: request → status code, response body (snapshot), side effects (DB rows,
  stored files, enqueued jobs). Include auth cases: anonymous, normal user, admin, and
  another user's resource.
- **Video/ML pipeline**: run on 1–3 short fixture clips (a few seconds, committed or
  fetched by a script) and snapshot the outputs: detections, keypoints, events,
  timestamps and frame indices. Use tolerances for floats. Pin model weights by hash.
- **DB/data logic**: fixture database state in → state out.
- **Frontend**: only where logic lives (state, data transforms); add a smoke e2e test for
  critical flows (login, upload, view analysis) if the target touches them.

Keep tests fast and deterministic (fixed seeds, frozen time, mocked external services).
Put them under `tests/characterization/<topic>/`. They must pass on the unchanged code
before refactoring starts. If an existing behaviour is clearly a bug, pin it anyway and
record it as a finding (section 7).

## 2. Refactor in small, deployable steps

- One concern per commit; every commit leaves the system working and the tests green.
- Prefer strangler-style changes for legacy modules: build the new path next to the old
  one, route callers over gradually (behind a feature flag if user-facing), then delete
  the old path in a separate commit once it's unused.
- Commit prefixes: `test:` for the safety net, `refactor:` for behaviour-preserving
  changes, `perf:` for optimizations, `chore(deps):` for upgrades. Never mix them.

## 3. Contracts that must not change silently

Stop and ask before changing any of these:

- Public API: routes, methods, request/response schemas, status codes, error formats,
  pagination, and anything the frontend or external partners call.
- Database schema: only through migrations, never by editing models alone (see section 4).
- Auth and permissions: who can see or modify which match, video or annotation.
- Stored data formats and storage keys/paths of videos, frames, results and exports.
- Job/queue payloads and task names (workers from the old release may still be running).
- Environment variables, config keys, CLI commands, cron schedules.
- ML inference: model version, preprocessing (resolution, frame sampling, normalization,
  coordinate systems), output format, thresholds. Preprocessing must stay identical to
  what the model was trained with.
- Logging/metric names that dashboards or alerts depend on.

## 4. Deployment safety

- Schema changes use expand → migrate → contract across separate deploys: add the new
  column/table, dual-write or backfill, switch reads, and remove the old one only later.
  Migrations must be reversible or come with a documented rollback.
- Assume old and new versions run at the same time during a deploy (API vs workers vs
  frontend cache); keep both readable for one release.
- Never touch production data, credentials or deploy targets from this session. Never
  commit secrets; if any are found in code, report them as a finding.
- Note in the report anything that needs a manual step at deploy time.

## 5. Optimization rules

- No optimization without a measurement. First record a baseline (latency, throughput,
  GPU/CPU/memory, query count, video processing time per minute of footage) with a
  repeatable script, then change one thing, re-measure and report before/after.
- Typical targets worth checking first: N+1 queries, missing indexes, synchronous video
  work inside request handlers, repeated decoding of the same video, model reloading per
  request, unbatched inference, oversized frontend bundles.
- An optimization that changes outputs (e.g. lower resolution, fewer frames, quantized
  model) is a behaviour change, not a refactor; it needs explicit approval and an
  accuracy comparison on the fixture clips.

## 6. Legacy cleanup

- Delete code only with evidence it is unused: no references (including dynamic and
  string ones), no route hits in logs if logs are available, not referenced by
  deployment config. Otherwise mark it `# DEPRECATED(<date>): <reason>` and list it.
- Dependency upgrades get their own branch/commits, one major upgrade at a time, with the
  characterization tests run before and after. Check the changelogs for breaking changes.
- Don't reformat untouched files. Introduce linters/formatters in a dedicated commit,
  not mixed into a refactor.

## 7. Report

Finish with:

- Commits, one line each.
- Tests added (what they pin) and their result before and after.
- Contract check: confirm that nothing from section 3 changed, or list what changed with approval.
- Deployment notes: migrations, flags, env changes, manual steps, rollback.
- Findings: bugs, security issues, dead code and performance hotspots noticed but not
  fixed, each with `file:line` and a severity.
- Suggested next slice to refactor, ordered by risk reduction per effort.
