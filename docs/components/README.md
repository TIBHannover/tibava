# Component documentation

How SportVid's components work and why, kept out of the source code. Each file covers one component or area and ends with its **Open TODOs**.

| Component | Document | Covers |
|---|---|---|
| Backend | [backend/plugin-runs.md](backend/plugin-runs.md) | Scheduling, dependencies, cancellation, live events and recovery of plugin runs |
| | [backend/calibration.md](backend/calibration.md) | Calibrations, lens snapshots, pitch models, projection, lens solve, pitch filter |
| | [backend/videos-and-files.md](backend/videos-and-files.md) | HLS conversion, uploads, storage quota, orphan cleanup, exports |
| | [backend/api-and-logging.md](backend/api-and-logging.md) | `ApiView`, access rules, log context and request IDs, bounding-box edits |
| | [backend/plugin-parameters.md](backend/plugin-parameters.md) | Parameter presets and defaults in the serializers |
| Frontend | [frontend/analysis-view.md](frontend/analysis-view.md) | Dashboard grid, picture-in-picture, cards, entity overlays |
| | [frontend/data-stores.md](frontend/data-stores.md) | Position data, tracker merges, calibration frames, plugin runs, event data |
| | [frontend/plugin-forms.md](frontend/plugin-forms.md) | Parameter flags, experience modes, object_tracker and calibration forms |
| Inference (Ray) | [inference/tracking.md](inference/tracking.md) | Object tracker, player trackers, refinement, camera motion, ball tracker, tracklet format |
| | [inference/detection.md](inference/detection.md) | Sliced (SAHI) inference, YOLOX input conventions |
| | [inference/calibration.md](inference/calibration.md) | Lens self-calibration solver, calibration plugins |
| | [inference/reid-and-teams.md](inference/reid-and-teams.md) | OSNet ReID, prototype gallery, global ids, team clustering |
| | [inference/serving.md](inference/serving.md) | Ray Serve runtime: cancellation, progress |
| | [inference/plugins.md](inference/plugins.md) | KPI computation, position-data conversion, floodlight, dbscan |
| Analyser | [analyser.md](analyser.md) | gRPC analyser: cancellation, open TODOs |
| Packages | [packages.md](packages.md) | Shared `data`, `interface`, `utils` packages |
| E2E test | [tests/e2e/README.md](../../tests/e2e/README.md) | E2E test against dev, its configuration and PromQL checks (German) |

## Comments in code vs. these documents

- A comment in the code says in a line or two what the code can't: a constraint, a non-obvious reason, a reference. Docstrings state the contract (inputs, outputs, units).
- Algorithm descriptions, design rationale, history ("used to …", "verified on …") and parameter guides belong here. The code points to them by file and heading, e.g. `docs/components/inference/tracking.md (Ball tracker)`.
- No commented-out code: git keeps it.
- No `TODO` / `FIXME` comments in merged code. Open work goes into the **Open TODOs** section of the component's document, naming the file and the function or class it concerns (not a line number, which drifts). When the work is done, delete the entry.
