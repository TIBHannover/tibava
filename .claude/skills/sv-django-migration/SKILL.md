---
name: sv-django-migration
description: Change the SportVid data model safely: makemigrations inside the container, numbering, choices changes, data on the servers, migrate after deploy. Use whenever backend models.py changes (fields, choices, indexes, models).
---

# Django migration

Read `docs/guidelines/django-migration.md` (repo root) and follow it. That file is the single source for this topic; this skill only says when to use it. Read it fresh each time rather than working from memory, and if the code no longer matches it, say so and fix the guideline.

Before you call the work done, go through `docs/guidelines/pr-checklist.md`.
