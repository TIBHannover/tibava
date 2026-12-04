# Plan: remove unused plugins

Status: done on 2026-11-17 in `75fc36ec`, merged into `develop` on 2026-11-19 (with `feature/sahi-player-crossing-relink`, `f3ff9d78`) and deployed on dev the same day (`deploy-dev` @ `121bb325`); not on prod yet. Decided by the user: keep the plugins in use and `pitch_filter`, remove `bytetrack` (replaced by `object_tracker`), keep the generic plugins, remove all specific ones; earlier commits keep the code. Steps 2–6 and 8 are done. Open: step 0 (counts, optional), step 7 (checkpoints on the servers) and the frontend items in FRONTEND.md › Plugin catalogue. `floodlight_convert` (listed below as in use) was removed later, on 2026-12-04, because `kpi_computation` replaced it (INFERENCE.md › Done). The rest of this file is the plan as written before the work.

**Generic** was read as: model-free plugins on generic data types (scalars, embeddings, clusters, video/audio), not tied to one feature. Kept that way: backend `aggregate_scalar`, `invert_scalar` (not deployed, so still not offered); Ray `aggregate_scalar`, `invert_scalar`, `aggregate_scalar_per_time`, `aggregate_list_scalar_per_time`, `min_max_norm`, `cosine_similarity`, `scalar_threshold`, `clustering`, `dbscanclustering`, `cluster_size_filter`, `video_to_audio`, `video_to_video`, `timeline_video_sampler`. Counted as specific and removed although model-free: `audio_rms`, `audio_freq` and `color_analysis` (each one analysis feature, the last one broken). `bytetrack`'s algorithm stays as one of `object_tracker`'s trackers (`tracker/bytetrack.py`, vendored `third_party/ByteTrack`, YOLOX checkpoints).

Frontend rule for this work: change `frontend/` only where it is trivial (e.g. deleting a catalogue entry). Everything else goes to [FRONTEND.md › Plugin catalogue](../FRONTEND.md#plugin-catalogue).

## What exists

A plugin has up to four parts: a backend task (`backend/tasks/<name>.py`, `@PluginManager.export_plugin`), optionally a serializer, the Ray plugins it calls (`ray_plugins`), and their Ray Serve applications in the four deploy files. The frontend offers a plugin only if `plugin/available` lists it, i.e. every Ray plugin of the task is deployed (`322c6acb`).

All four deploy files deploy the same 11 Ray applications (`deploy.dev.yml` without `bytetrack`): `object_tracker`, `team_clustering`, `osnet_reid`, `calibration_static_dlt`, `calibration_lens_solve`, `kpi_computation`, `floodlight_convert`, `posdata_convert`, `thumbnail_generator`, `camera_motion_classifier`, `bytetrack`.

### A. In use (keep)

| Backend task | Notes |
|---|---|
| `object_tracker`, `team_clustering`, `osnet_reid`, `kpi_computation`, `floodlight_convert`, `posdata_convert` | position-data pipeline |
| `calibration_static_dlt`, `calibration_lens_solve` | calibration |
| `thumbnail`, `camera_motion_classification` | run automatically after every upload |
| `pitch_filter` | backend only, no Ray plugin, added 2026-11-03. **No frontend entry**: nothing in the UI starts it. Decide whether it gets a form (FRONTEND.md) or stays API-only. |

### B. Legacy: `bytetrack`

Replaced by `object_tracker` (BACKEND.md › remove the bytetrack task). Still deployed locally and on prod, switched off on dev (`DISABLED` in `tests/config/test_deploy_files.py`). The frontend treats bytetrack runs as a tracking source in nine files (`stores/bboxes.js`, `stores/position_data.js`, `useObjectTrackerPlayerRuns.js`, `usePositionDataStatus.js`, `ModalPositionDataSelect.vue`, …), so removing it is not a trivial frontend change. Separate step at the end; first count its runs on the servers.

### C. Dormant: no Ray application anywhere (14 backend tasks)

Hidden in the UI since `322c6acb`, rejected by `plugin/run/new`. Proposed: **remove** unless marked keep in step 1.

| Backend task | Ray plugins it needs | Notes |
|---|---|---|
| `whisper` | `video_to_audio`, `whisper` | transcripts; `tests/plugins/test_provenance.py` uses it as "a plugin without a serializer" |
| `clip` | `clip_image_embedding`, `clip_probs`, `min_max_norm` | |
| `x_clip` | `x_clip_video_embedding`, `x_clip_probs`, `min_max_norm` | |
| `ocr_video_detector_onnx` | `ocr_video_detector_onnx` | old `BboxesData` type |
| `shotdetection` | `transnet_shotdetection` | a disabled checkbox in `ModalVideoUpload.vue` |
| `audio_rms`, `audio_freq` | `audio_*_analysis`, `video_to_audio` | |
| `color_analysis` | `color_analyser` | **broken**: calls `extract_all` on `ListData` |
| `shot_type_classification` | `shot_type_classifier`, `shot_annotator` | **broken**: same `extract_all` bug |
| `face_clustering` | insightface detector/features, clustering, filters | `get_results()` reads a `PluginRun.results` field that does not exist, so it already returns nothing |
| `insightface_identification` | insightface detector/features (image + video), `cosine_similarity`, `aggregate_scalar_per_time` | the only real user of plugin-run file uploads (`549e9560`) |
| `cluster_to_scalar` | as above | started from `ClusterItemCard.vue` on face clusters |
| `aggregate_scalar`, `invert_scalar` | `aggregate_scalar`, `invert_scalar` | timeline arithmetic, cheap; the only dormant ones without models |

### D. Ray plugins no backend task calls

`aggregate_list_scalar_per_time`, `clip_text_embedding`, `x_clip_text_embedding`, `insightface_video_gender_age_calculator`, `scalar_threshold`, `timeline_video_sampler`, `video_to_video`; plus the commented-out `xclip_annotation` and `insightface_image_gender_age_calculator`. Proposed: remove.

### E. Frontend catalogue entries without any backend task

`ModalPlugin.vue` lists 10 plugins the backend has never had (or no longer has): `audio_amp`, `blip_vqa`, `clip_ontology`, `color_brightness_analysis`, `deepface_emotion`, `insightface_facesize`, `place_clustering`, `places_classification`, `shot_density`, `shot_scalar_annotation`. `plugin/available` already hides them.

## Steps

### 0. Count what exists on the servers (read-only)

Old runs and results of a removed plugin stay in the database and on disk; the frontend draws results by their `PluginRunResult` type, not by the plugin. Before deciding, know what is there:

```sh
./manage.sh <env> shell backend
python3 backend/src/backend/manage.py shell -c "
from django.db.models import Count, Max
from backend.models import PluginRun
for r in PluginRun.objects.values('type', 'status').annotate(n=Count('id'), last=Max('date')).order_by('type'):
    print(r)"
```

### 1. Decide per plugin

One line per plugin from C and D: remove, or keep (and then deploy it, i.e. add Ray applications to all four deploy files and fix it). Default: remove all of C and D. `aggregate_scalar`/`invert_scalar` are the only candidates I would consider keeping, because they need no model and would work once deployed.

### 2. Remove the dormant plugins (backend + Ray)

Per plugin: the backend task and its import in `tasks/__init__.py`, its serializer if any, the Ray plugin modules only it uses, model-specific helpers, and tests that use it. `tests/plugins/test_provenance.py` and `tests/jobs/test_plugin_uploads.py` use `whisper` as "a plugin without a serializer"; switch them to a `register_plugin` stand-in. Git history keeps the code.

Keep:

- the data types in `packages/data` (`FacesData`, `KpssData`, `ImageEmbeddings`, `StringData`, …): old results are loaded through them, and the analyser/proto enums must stay stable;
- `PluginRunResult` types and the result views;
- old `PluginRun` rows. They stay readable; a re-queue reports `unknown_plugin`, a re-run is impossible (as today).

`clip_ontology`/`insightface_identification` were the only plugins with file fields. If both go, decide whether the plugin-run upload path (`backend/plugin_uploads.py`, `_files`) stays as a generic feature or goes too.

### 3. Remove unused Ray plugins (D)

Delete the modules; `test_deploy_files.py` reads the registered names from the source, so nothing else changes.

### 4. Drop dependencies only removed plugins needed

From `inference_ray/pyproject.toml`, if their importers go: `open-clip-torch` (clip), `librosa` (audio, whisper), `transformers` (whisper), `onnxruntime-gpu` (insightface features, ocr, xclip), `scikit-image` (gender/age). Already unused today: `qdrant-client`, `h5py`. Re-lock with `uv lock`, rebuild the Ray image, and compare its size. Check `third_party/` before dropping anything (sportsreid needs `timm`).

### 5. Guard against new dormant plugins

Add to `tests/config/test_deploy_files.py`: every backend task's `ray_plugins` are deployed in `deploy.cuda.yml` (with an explicit allowlist for exceptions), and every registered Ray plugin is used by a backend task. Then a plugin can't silently fall out of the catalogue again.

### 6. Frontend (trivial part only)

Delete the `ModalPlugin.vue` entries of removed and never-existing plugins (C and E), their `modal.plugin.<name>.*` keys in `en.json`/`de.json`, and the disabled `shotdetection` option in `ModalVideoUpload.vue`. That is deleting list entries; if anything more is needed (e.g. `ClusterItemCard.vue`'s `cluster_to_scalar` button, face-cluster views), leave it and record it in FRONTEND.md.

### 7. Models on the servers

Checkpoints under `/models` used only by removed plugins (insightface, CLIP, X-CLIP, whisper, transnet, OCR) can be deleted on the servers by hand. List them first; nothing in the repo manages them.

### 8. `bytetrack` (later)

After step 0: if no one uses bytetrack runs any more, remove the Ray application from `deploy.yml`/`deploy.cuda.yml`/`deploy.prod.yml`, the task, the Ray plugin and the `tracking` optional dependency group (`bytetrack`, `torchreid`, `gta-link`; check what `object_tracker` still imports from it). The frontend's bytetrack handling becomes a FRONTEND.md item.

## Tests

- Existing suite stays green; the catalogue tests (`tests/plugins/test_catalogue.py`) and deploy-file tests cover what the UI can still offer.
- New guard tests from step 5.
- A run of a removed plugin type is listed with its results (`plugin/run/list?add_results=true`, `plugin/run/result/list`) and `plugin/run/new` rejects the type.
