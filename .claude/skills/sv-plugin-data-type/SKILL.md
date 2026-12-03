---
name: sv-plugin-data-type
description: Add a SportVid data type in packages/data and its PluginDataType enum value in analyser.proto, regenerate the gRPC stubs with grpcio-tools 1.71.0, PluginRunResult type. Use when a plugin needs a new input/output type or when changing the proto.
---

# Plugin data type

Read `docs/guidelines/plugin-data-type.md` (repo root) and follow it. That file is the single source for this topic; this skill only says when to use it. Read it fresh each time rather than working from memory, and if the code no longer matches it, say so and fix the guideline.

Before you call the work done, go through `docs/guidelines/pr-checklist.md`.
