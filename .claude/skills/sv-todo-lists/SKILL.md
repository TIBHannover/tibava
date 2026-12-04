---
name: sv-todo-lists
description: Maintain SportVid's open-work lists in docs/todos/ (BACKEND, FRONTEND, INFERENCE, INFRA, PIPELINE): add, close or move items, sources (code/audit), Done sections with commit hashes, sweeps against the commit history and code TODO comments. Use when adding a TODO, finishing a listed task, or checking whether the lists are up to date.
---

# TODO lists

Read `docs/todos/README.md` (repo root) and follow its **Conventions** section; that file is the single source. Read it fresh each time.

For a sweep: compare the "Status" and "Done" sections with `git log` on `develop` and the deploy branches, check every `#L` line link still points at the line it describes, check that the code has no TODO/FIXME comments outside `inference_ray/third_party/` (move any you find to the component's **Open TODOs** in `docs/components/`), check that every `code` item matches an Open TODOs entry there and vice versa, then add a dated line to the README's status history.
