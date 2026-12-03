# Inference TODOs

gRPC analyser (`analyser/`), Ray Serve plugins (`inference_ray/`) and the shared packages (`packages/`). Paths below are relative to the repo root. See [README.md](README.md) for the conventions. Research-level work per pipeline stage is in [PIPELINE.md](PIPELINE.md).

## Plugin catalogue

- [ ] Delete the checkpoints that only removed plugins used (InsightFace, CLIP, X-CLIP, Whisper, TransNet, OCR, the standalone ByteTrack run) from `/models` on the servers, by hand; list them first. The YOLOX ByteTrack checkpoints stay: `object_tracker`'s `yolox` detector uses them. Step 7 of [inference/plugin-cleanup.md](inference/plugin-cleanup.md).
- [ ] `aggregate_scalar` and `invert_scalar` (generic, kept) have no Ray application, so they are not offered. Deploy them if they should be usable (an entry in all four deploy files, and remove them from `GENERIC_UNDEPLOYED_TASKS` in `tests/config/test_deploy_files.py`).

## Analyser (gRPC server)

- [ ] **Old copies in `/data`.** Since `f874bad5` an uploaded file is stored once under an ID derived from its content. Everything uploaded before (one copy per plugin run and video, random IDs) and all intermediate results stay in `/data` for good: nothing references them after their run. An age-based sweep (entries older than about 2 days, through `DataManager.delete()` so the result cache is cleared too) is now safe, because a cache hit checks that its data still exists. Partial uploads (`<id>.zip.partial-*`) of a crashed analyser are left behind as well. Deleting a video in the backend doesn't reach the analyser either: there is no delete call over gRPC, so the video's data and result-cache entries in Valkey stay until such a sweep. (code · [manager.py](../../packages/data/src/data/manager.py))
- [ ] **Cancellation inside Ray.** When a run is cancelled, the analyser closes the HTTP session, but the plugin's `call()` keeps running in its Ray worker thread until it returns. Check that `session.close()` interrupts in-flight requests quickly, and pass a cancel event into `AnalyserPlugin.call()` that long-running plugins check periodically (T12). The HTTP timeouts are done (see below). (code · `server.py` → [analyser.md](../components/analyser.md); `inference plugin.py` → [inference/serving.md](../components/inference/serving.md))
- [ ] Clean up the `cancel_events` and `sessions` dicts periodically. They grow without bound in a long-running analyser. (code · `server.py` → [analyser.md](../components/analyser.md))
- [ ] The result-cache key ignores the plugin config (`config={}`). Include it, or document that config changes need a `version` bump. (code · `server.py` → [analyser.md](../components/analyser.md))
- [ ] `plugin_status()` (which polls Ray's application API) may not belong in `AnalyserPluginManager`. Decide where it lives and give the request a timeout. (code · `inference plugin.py` → [inference/serving.md](../components/inference/serving.md))
- [ ] Add a "force re-run" flag that bypasses the result cache. (The CLI script whose TODO asked for it, `analyser/src/bin/run_plugin/bytetrack.py`, was removed with the plugin cleanup.)

## Ray Serve configuration and performance

- [ ] **Check that uploads and plugin runs actually run in parallel.** In the last test nothing ran in parallel. Verify it in the Ray Serve dashboard. Every application has `max_replicas: 1` and `max_ongoing_requests: 2`, so at most two requests per plugin run concurrently by design.
  - [ ] Review and optimise the Ray Serve autoscaling configuration ([Autoscaling Guide](https://docs.ray.io/en/latest/serve/autoscaling-guide.html)).

## Detection and tracking (pipeline stage 3)

- [ ] **Several checkpoints per detector, chosen by name.** Each detector accepts only its preset. Extend this to an allowlist of named checkpoints per detector (e.g. per sport) and pick the RF-DETR variant from the model name instead of always `RFDETRLarge` (ADR 0004). (code · `serializers/object_tracker.py` → [backend/plugin-parameters.md](../components/backend/plugin-parameters.md); `rfdetr.py` → [inference/detection.md](../components/inference/detection.md))
- [ ] `object_tracker`: batch decoding with a `VideoBatcher` for mini-batch inference. (code · `object_tracker.py` → [inference/tracking.md](../components/inference/tracking.md))
- [ ] `object_tracker`: check tracker performance on 90-minute-plus footage. (the code comment is gone since the tracker rework of 2026-11-02..06; still untested)
- [ ] `object_tracker`: the team/role assignment assumes team sports. Make it sport-agnostic. (code · `object_tracker.py` → [inference/tracking.md](../components/inference/tracking.md))

## ReID and team assignment (pipeline stage 4)

- [ ] The ReID and team-assignment code was reworked on 2026-11-02..06 (presets in `reid_models.py`, `team_clustering` takes a `reid_preset`). The four older items here (`.tarh` checkpoint name, `sportsreid` checkpoints, ReID into team clustering, coordinate normalization) lost their code comments in that rework and were removed from this list on 2026-11-13 without re-testing; re-add what is still open.
- [ ] Review the identity gallery ([reid/gallery.py](../../inference_ray/src/inference_ray/plugins/reid/gallery.py), one EMA prototype per identity, `ema_alpha` 0.95) and decide what to improve. One candidate is a quality-gated update (PIPELINE.md stage 4): only confident, sharp crops update a prototype, so embeddings from blurred or dark frames don't pull it away.
- [ ] Improve the appearance model used for tracklet association ([tracker/appearance.py](../../inference_ray/src/inference_ray/plugins/tracker/appearance.py)), e.g. by fine-tuning it on in-domain footage.
- [ ] The re-linker's thresholds (`gta_link.merge_dist_thres`, `relink.reassign_thres`) were chosen with the OSNet-AIN embeddings. The `deit_l_sportsreid` preset raises `merge_dist_thres` but leaves `reassign_thres` alone; check the re-linker with DeiT before recommending that preset. ([serializers/object_tracker.py](../../backend/src/backend/backend/serializers/object_tracker.py))
- [ ] **Mixed ReID variant for non-football footage: OSNet-AIN inside Deep-EIoU, DeiT-L inside GTA-Link.** `deit_l_sportsreid` beats `osnet_ain` on other sports (trak-lab `reports/findings/detection.md` §22: IDF1 0.637 vs. 0.596 over the 11 zero-shot groups) but costs ~3× the tracker time, because Deep-EIoU embeds every detection. GTA-Link only embeds the output boxes once, so DeiT-L there may keep most of the gain at a fraction of the cost. Not tested yet: run it in trak first (its sweeps already set `player_tracker.tracker_cfg.gta_link.model_path` apart from the tracker's ReID model, e.g. a variant in `reports/sweeps/zeroshot.yaml`), on the zero-shot held-out sequences and the DSHS clips, with wall time. If it pays off, SportVid needs a separate preset for GTA-Link: today one `tracker_params.reid_preset` sets both ([serializers/object_tracker.py](../../backend/src/backend/backend/serializers/object_tracker.py)), and the item above (re-linker thresholds with DeiT) applies to it as well.

## Calibration (pipeline stage 2)

- [ ] Lens profiles: only the **labels** of stabilisation (EIS) modes are GoPro-specific. Profiles come from the Gyroflow database for all makers, and every maker's EIS crop is read from the profile's `compatible_settings` and applied; but `EIS_MODE_NAMES` only names GoPro's Gyroflow suffixes (`hseis`, `hsboost`, …), so other makers' modes show as "crop 0.8". Add their suffixes if the labels matter. (code · `lens.py` → [backend/calibration.md](../components/backend/calibration.md))
- [ ] `calibration_static_dlt`: reject degenerate point correspondences (tight clusters, near-colinear points, small convex hull, narrow strip). (code · `calibration_static_dlt.py` → [inference/calibration.md](../components/inference/calibration.md))
- [ ] `calibration_static_dlt`: return a validity flag with the homography so failed checks aren't used for projection. This is the start of the "uncalibrated" fallback mode in PIPELINE.md stage 2. (code · `calibration_static_dlt.py` → [inference/calibration.md](../components/inference/calibration.md))

## Other plugins

- [ ] `floodlight_convert`: KPI computation and choice of output type (see `packages/data/.../tracking_data.py`). Deployed, but every run raises NameError (undefined `xy`); Ruff exempts the file until this is decided (`1ff1d803`). (code · `floodlight_convert.py` → [inference/plugins.md](../components/inference/plugins.md))
- [ ] `dbscan`: drop noise results (`cluster id = -1`). (code · `dbscan.py` → [inference/plugins.md](../components/inference/plugins.md))

## ML provenance and preprocessing (ADR 0004)

- [ ] Document each model plugin's input contract (imgsz/resolution, frame sampling, normalization, coordinate convention, class-index map) and link it to the training config in trak/simcalib (T16).

## Shared packages

- [ ] **Generate the protobuf/gRPC stubs automatically** when a data type is added. Today it's a manual `grpc_tools.protoc` run plus fixing the import line by hand (see `docs/guidelines/plugin-data-type.md`).
- [ ] `FloodlightData.meta_data` / `xy_pos`: document the format, or replace them with typed fields. (code · `floodlight_data.py` → [packages.md](../components/packages.md))
- [ ] `utils.plugin.Manager`: add config merge tools. (code · `manager.py` → [packages.md](../components/packages.md))
- [ ] **GPU video decoding is disabled.** Encoding uses NVENC by `HLS_ENCODER`. The `hwaccel` input options in `video_converter.py` are commented out, so decoding always runs on the CPU (by design so far, see BACKEND.md › Done). Remove the dead option list or enable it. ([video_converter.py:94](../../packages/utils/src/utils/video_converter.py#L94))

## Done (delete after the next release note)

`a3a0c99c`, `1b038fa1`, `657cd360` and `bc2d72c0` came from PR #50, merged into `develop` on 2026-12-03 (`61b25426`), not deployed yet. `75fc36ec`, `7d33cb1b` and `2d4b2219` were merged into `develop` on 2026-11-19 (`f3ff9d78`); they, `8b856055` and `f874bad5` are deployed on dev (`deploy-dev` @ `121bb325`, 2026-11-19), not on prod. `9bb11357` is on `develop` since 2026-11-24 (`8d955be0`) and not deployed. All other hashes are deployed on both servers with `0635f1f1` (2026-11-06).

- [x] Plugin cleanup ([inference/plugin-cleanup.md](inference/plugin-cleanup.md)): removed the model-specific Ray plugins (CLIP, X-CLIP, Whisper, OCR, TransNet shot detection, InsightFace detector/features/gender-age, face size filter, colour, shot type, shot annotation, audio RMS/frequency) and the standalone `bytetrack` plugin with its deploy entries and CLI script. 23 Ray plugins remain: 10 deployed, 13 generic building blocks kept undeployed. `inference_ray` lost seven direct dependencies (`open-clip-torch`, `librosa`, `onnxruntime-gpu`, `scikit-image`, `transformers`, `h5py`, `qdrant-client`; 29 packages in the lock, `numba` among them; `transformers` and `h5py` stay as dependencies of other packages). `tests/config/test_deploy_files.py` fails when a backend plugin can't run on the local stack or a Ray plugin is unused, apart from the listed generic ones. Checked in a clean environment built from the new lock: all Ray modules import, 23 plugins register. The `BboxData` TODO and the items about bytetrack, insightface seeking and the xclip comment went with the code (`75fc36ec`).
- [x] V7 Ray logs a request's inputs and parameters at DEBUG, not ERROR (`8b856055`).
- [x] Player detection and tracking (`7d33cb1b`; `object_tracker` 0.5): new detector `yolox_sn_player_sahi` (YOLOX-L on the top-row tiles plus the whole frame, boxes cut by an inner tile border dropped, `detector/slicing.py`); GTA-Link can cut tracklets at player crossings (`tracker/crossings.py`) and re-link the pieces (`tracker/relink.py`), both on in the Deep-EIoU preset; GTA-Link's no-op `use_connect` removed. Tests: `tests/plugins/test_sliced_player_detector.py`, `tests/plugins/test_crossing_relink.py`.
- [x] Kalman ball tracker (`7d33cb1b`, `2d4b2219`): online linking, the whole-clip static-object filter and the `pwca` motion model removed; a decoy rule in the global linker leaves still "balls" seen for over a minute out of the path (`decoy_tracklets`); defaults `max_gap` 20 and `player_hint` off. The backend accepts only `min_conf`, `init_conf`, `gate_px`, `max_gap`, `player_hint`, `decoy_tracklets` and `min_fps`; other keys of older runs are ignored with a warning. Tests: `tests/plugins/test_ball_tracker.py`.
- [x] Every detector preset runs in FP16 on CUDA by default (`fp16`, Ultralytics `half`; FP32 on the CPU). YOLO11 now passes `quantize=16` per call instead of casting the model once, which Ultralytics' predictor undid, so `half` used to have no effect. `object_tracker` stays at 0.5; default runs miss the result cache anyway because their parameters changed (`9bb11357`, `tests/plugins/test_object_tracker_params.py`).
- [x] The analyser stores each uploaded file once. The client derives the data ID from the file's content and sends nothing if `check_data` finds it. The server writes to a partial file, checks the content against the ID and moves it into place, so concurrent uploads end in one file. `DataManager.exists()` replaces the missing `check()`, and a result-cache hit checks that its data still exists. Old copies are open above (`f874bad5`, `tests/data/test_analyser_uploads.py`).

- [x] 🔴 B3 model files only from the server-side allowlist: detector files must equal the preset in `DETECTOR_DEFAULTS`, the ReID checkpoint is a choice of `MODEL_CHECKPOINTS`, and Ray loads only paths under `/models` (`utils.model_paths.checked_model_path`) (`c98278c1`, ADR 0004).
- [x] 🔴 B6 plugins whose Ray plugins aren't deployed are no longer offered or accepted (`322c6acb`); deploying or retiring them is open above.
- [x] V3 analyser → Ray HTTP calls have timeouts: connect 10 s, read `PLUGIN_RUN_TIMEOUT` (`e4702ee4`).
- [x] V4 the Ray plugin names and deployed versions are recorded with every run (`PluginRun.provenance`) (`bc14309a`).
- [x] `ValkeyCache.delete()` builds its key from its `data_id` argument instead of the builtin `id`, and returns a bool. Still unused; the `/data` sweep and cache invalidation need it (`a3a0c99c`).
- [x] Plugin errors are reported instead of swallowed: the Ray deployment answers `{"error": {"type", "message"}}` (500/404), `AnalyserPluginManager` raises `PluginJobError` with a cause instead of returning `[]`/`None`, and the analyser reports it through `GetPluginStatusResponse.error_type`/`error_message` (BACKEND.md › Done for the run side). Also fixed: with `--no_cache` every job crashed with a NameError, and `upload_data`'s error path read `data.id` before `data` was set (`1b038fa1`).
- [x] Result cache and provenance keyed on model file content: the analyser hashes every file under `/models` that a job's parameters name (`utils.model_paths.model_fingerprints()`, remembered per path, size and mtime) and puts the hashes into the cache key and the run's `provenance` (`models`). A checkpoint replaced under the same name is recomputed; keys of model-free plugins are unchanged (`657cd360`).
- [x] "Bump `version=` on every plugin logic change" is enforced: `tests/plugins/test_ray_plugin_versions.py` pins each Ray plugin's version and a fingerprint of its logic in `ray_plugin_versions.json` and fails on a logic change without a bump (`bc2d72c0`; re-pin command in `docs/guidelines/ray-plugin.md`).
