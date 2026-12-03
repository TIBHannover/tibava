---
name: sv-celery-task
description: Write SportVid background or scheduled Celery tasks: queues io/gpu, time limits the threads pool ignores, idempotency, deleted-row handling, beat schedule. Use for slow work, background jobs or periodic jobs (not plugin tasks, see sv-plugin-backend-task).
---

# Celery task

Read `docs/guidelines/celery-task.md` (repo root) and follow it. That file is the single source for this topic; this skill only says when to use it. Read it fresh each time rather than working from memory, and if the code no longer matches it, say so and fix the guideline.

Before you call the work done, go through `docs/guidelines/pr-checklist.md`.
