# Plugin parameters (`backend/serializers/`)

Notes on the parameter presets and defaults in the DRF serializers. Code: `backend/src/backend/backend/serializers/`.

## `object_tracker`

### yolox_sn_player_sahi

`default_yolox_sn_player_sahi_params`: a YOLOX-L player model trained on 608×1088 tiles of SoccerNet-GSR (and its whole frames, letterboxed), for fixed wide cameras whose far players are too small for `yolox_sn_player`.

- It runs sliced (SAHI): on 1920×1080 the grid is 2×2 tiles, each zoomed ×1.32 to the model input, plus the whole frame, which keeps near players intact.
- Only the top row of tiles runs (`tiles [0, 1]`): a camera beside the pitch sees the far half in the upper half of the image. For a camera with far players in the lower half, set `sahi.tiles` to null (all four tiles: five passes per frame instead of three).
- Boxes merge by NMS, so neighbouring players stay apart, and the partial box of a player cut by an inner tile border is dropped (`drop_border_px`): the tiles overlap by more than a player's height, so the player is whole elsewhere.

### ByteTrack

Example settings for `[track_thresh, track_buffer, match_thresh]`:

| Setting | Values |
|---|---|
| balanced | `[0.5, 60, 0.7]` |
| conservative | `[0.5, 60, 0.75]` |
| occlusion-heavy | `[0.45, 90, 0.7]` |

`track_buffer` counts frames at 30 fps (ByteTrack's convention): the plugin scales it to the decoding rate, so it is a duration (150 = 5 s at any fps).

### Other notes

- Offline refinements (`inference_ray` `plugins/tracker/refine.py`) are available to every tracker. The ReID model files are fixed presets (`reid_models.py`; weights are unpickled when loaded, so a client must never choose the file): `tracker_params.reid_preset` picks one for Deep-EIoU and GTA-Link.
- Ball detector: another instance of a detector preset (same model files), with its own parameters, only for detectors whose preset model has a ball class. The low confidence floor (0.10) is deliberate: the ball tracker gates weak candidates itself (`min_conf` / `init_conf`).
- Kalman ball tracker: the plugin holds the defaults of all its parameters (`ball_tracker.DEFAULTS`); a request may override a few, which every run records. Frame-based values are given at 30 fps and scaled to the decoding rate by the plugin.
- `export_embeddings` (both trackers, default on): store one embedding per track with the tracklets for `team_clustering`; without GTA-Link a tracker exports none.
- UI defaults: `yolox_sn_player_sahi` with `deep_eiou` at the video's frame rate (the API defaults stay `yolox_sportsmot`, no tracker, 10 fps). Player runs can add `yolox_sn_ball` as ball detector (default none).

### Open TODOs

- Checkpoint presets: dynamic checkpoint loading based on context / sport type. Each detector accepts only its preset; extend this to an allowlist of named checkpoints per detector (ADR 0004). See also `rfdetr.py` in [inference/detection.md](../inference/detection.md).

## `osnet_reid`

The embedding is a preset (`reid_models.py`, `reid_preset`). Older clients name an architecture instead (`model_name`, the MS+D+C OSNets) and may send a checkpoint: both stay accepted, and `validate()` replaces the checkpoint with the preset's file (the weights are loaded strictly, so the file follows the model).

## `team_clustering`

Defaults: KMeans into K=2 clusters of the embeddings alone (`embedding_source: tracker`: the tracker's exported ones when the run has them, else OSNet-AIN crops). The frontend sends its own values for most of these (`usePluginParams.js`), but not `hsv_only` / `embedding_only` / `embedding_source`.

Bystander tracks (`pitch_filter` marks the tracks off the pitch so) are neither clustered nor written to the mapping, so they stay bystanders. A tracker run that a team result was merged into carries bystanders from that result too (its tracks without a team).
