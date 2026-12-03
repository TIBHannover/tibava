# 0004 — ML provenance and checkpoint allowlist

- Status: accepted
- Date: 2026-10-23
- Rules: T15, T16 (`ARCHITECTURE.md` Part B)
- Implementation (checked 2026-10-30 on `develop` @ `48960b6`): **partial.** 2 and 4 are done (one allowlisted preset per detector, `MODEL_CHECKPOINTS` for ReID, Ray loads only under `/models`; parameters stored per run). 1: parameters and Ray plugin versions are recorded; the backend task version is not. 3: no input contracts or model cards yet. Open work: `docs/todos/INFERENCE.md` › ML provenance, `BACKEND.md` › Data model.

## Context

`PluginRun` stores neither the parameters, nor plugin versions, nor the model checkpoint, so a result can't be traced to the model or threshold that produced it. The detector `checkpoint` is a free-text field that flows from the client into `YOLO(...)` / RF-DETR loading inside Ray. Serving defaults such as `imgsz`, `conf`, resolution and class lists aren't linked to the training configurations (trak, simcalib).

## Decision

1. Each `PluginRun` persists its validated parameters, the backend plugin version, the Ray plugin version(s) and the checkpoint identifier.
2. Checkpoints are chosen by name from a server-side allowlist that maps to files under `/models`. Clients never send paths or URLs, and Ray rejects paths outside `/models`.
3. Each model plugin documents and enforces its input contract: resolution/imgsz, frame sampling, normalization, coordinate convention and class-index map. It references the training config version it matches (a model card next to the checkpoint).
4. Thresholds remain configurable per run and are stored with the run.

## Consequences

- A migration adds the provenance fields to `PluginRun`. Old rows keep them empty. *(Done: migration 0061, `4edddf3`.)*
- The frontend sends checkpoint names instead of paths. `OSNET_REID_MODEL_CHECKPOINT_MAP` and the serializer defaults move into the allowlist.
