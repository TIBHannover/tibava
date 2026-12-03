---
name: platform-align
description: Check that the SportVid platform code matches its intended architecture, conventions and feature specs (ARCHITECTURE.md, ADRs, API specs, CLAUDE.md, feature plans), report drift and deployment risks, and bootstrap an architecture document if none exists. Use before refactoring a module, before a release or deployment, when adding a feature, or when asked whether the code follows the architecture.
allowed-tools: Read Grep Glob Bash(git log *) Bash(git diff *) Bash(git status *)
---

# Architecture & spec alignment audit for SportVid

Goal: a clear picture of where the code matches the intended architecture, where it
drifts, and what blocks safe deployment, so refactoring work goes where it matters most.
This is an audit: do not edit application code. The only files this skill may write are
the report and, in bootstrap mode, a draft architecture document.

Scope: $ARGUMENTS
(e.g. `backend/analysis/`, `feature: event detection`, `pre-release`, or empty for the
whole platform at a high level)

## Mode selection

- If no ARCHITECTURE.md / ADRs / conventions section in CLAUDE.md exist, use
  **bootstrap mode** (section 1).
- Otherwise run the **audit** (sections 2–5) against those documents.

## 1. Bootstrap mode: describe what is, then agree on what should be

1. Reverse-engineer the current architecture: components (frontend, API, workers, ML
   inference, database, object storage, queue, external services), how they communicate,
   where data lives, the request flow and the video-processing flow, and how it's built
   and deployed.
2. Draft `ARCHITECTURE.md` with two clearly separated parts:
   - **As-is**: what the code does today, with `file:line` evidence.
   - **Target (proposed)**: module boundaries and layering, where business logic lives,
     how long-running video/ML work runs (async jobs, not request handlers), API
     conventions, config/secrets handling, error handling and logging, testing strategy.
     Mark every target rule as a proposal.
3. Ask the user to confirm, change or reject each target rule. Only confirmed rules
   become the spec for later audits; record major decisions as short ADRs in
   `docs/adr/NNNN-<title>.md`.

## 2. Extract checkable rules from the spec

List the rules as numbered, verifiable statements, e.g.:
- Layering: "route handlers don't access the DB directly", "frontend talks only to the
  public API", "ML inference is only reached through the inference service/worker".
- Responsibilities: one place for auth checks, one place per domain concept (match,
  video, player, event, annotation), no duplicated business logic.
- API: matches the OpenAPI/spec docs, consistent naming, error format, versioning,
  pagination.
- Data: schema changes only through migrations, storage path conventions, retention.
- Config: all settings from env/config, no hard-coded URLs, paths or credentials.
- ML serving: model version pinned and logged with results; preprocessing in serving
  identical to training (resolution, frame rate/sampling, normalization, coordinate
  conventions, class/keypoint index mapping); thresholds configurable.
- Feature specs: planned features (e.g. pose estimation, action and event detection)
  have a defined place in the architecture and a defined output schema.

Show the rule list before auditing and ask whether anything is missing or out of scope.

## 3. Audit

For each rule, check the code and classify it:
- ✅ **Aligned**
- ❌ **Violation**: with `file:line`, what the code does instead
- ⚠️ **Partial / inconsistent**: followed in some places, not in others (count them)
- 🔍 **Unverifiable from code**: say what would settle it (deploy config, logs, a run)

Then run a reverse pass for drift the spec doesn't cover: new patterns introduced ad hoc,
duplicate implementations of the same thing, dead or orphaned modules, and components
that don't appear in the architecture at all.

## 4. Deployment-readiness checks (always run)

- Secrets or credentials in the repo or its git history; debug flags enabled by default.
- Authorization gaps: endpoints without permission checks, IDs that let one user access
  another user's matches or videos.
- Unbounded work in request handlers (video decoding, inference, large exports).
- Missing timeouts and retries on external calls and jobs; no idempotency for retried jobs.
- Migrations missing or out of sync with models.
- No health checks, structured logging or error reporting; unpinned dependencies; no
  reproducible build (lockfiles, container image tags).
- Test coverage of critical flows (login, upload, processing, viewing results). List
  what's untested; that list feeds the test plan.

## 5. Report

Write `ALIGNMENT_REPORT.md` (or post in chat if the user prefers):
1. Verdict in one paragraph: how far the code is from the target, and whether it's safe
   to deploy as is.
2. Table: `# | rule | status | evidence (file:line) | impact | effort`.
3. Deployment blockers first, then violations ordered by impact, then drift.
4. A refactoring roadmap: slices ready to hand to `/platform-refactor`, ordered by risk
   reduction per effort, each with the characterization tests it will need.
5. Spec gaps: places where the architecture doc is silent or outdated, with a proposed
   rule each, to be confirmed by the user, never adopted on your own.
