# Tracking (`inference_ray/plugins/object_tracker.py`, `plugins/tracker/`)

How the `object_tracker` plugin turns detections into player tracks and one ball track. Code: `inference_ray/src/inference_ray/plugins/`.

## Object tracker

`object_tracker.py`, class `ObjectTracker`: detectors → player tracker + ball tracker → tracklets, in stages.

1. **Detection** over the decoded video: the (player) detector, and the optional ball detector, a second detector instance with its own parameters (`ball_detector` / `ball_detector_params`). Either can run sliced (`sahi`, SAHI-style tiles, see [detection.md](detection.md#sliced-inference)).
2. **Routing** by `output_class_mapping`: the `entity_type: ball` classes never reach the player tracker. The ball candidates come from the ball detector when it runs (the player detector's ball class is dropped), else from the player detector.
3. **Player tracking** (`tracker`: `bytetrack` | `deep_eiou`), frame by frame inside the detection loop with the frame's pixels (appearance embeddings), then `Tracker.finalize` once over the whole clip (GTA-Link, optionally cutting the tracklets at crossings and re-linking the pieces; interpolation).
4. **Per-track class votes** (`TrackClassMapper`) give each track its default team.
5. **Ball tracking** (`ball_tracker`: `kalman`) over the whole clip, with the player tracks as kick hints. Without a ball tracker, or below its `min_fps`, the candidates are written untracked. For the ball tracker the camera motion is estimated in the detection loop (`camera_motion_params`, [Camera motion](#camera-motion), the player detector's boxes masked) and compensated if the camera moves.
6. **Output**: player tracks, the ball (entity id 0, team `BALL`), and in detection-only runs (no tracker) the other detections untracked (entity id 0).

### Tracker interface

`tracker/tracker.py`, class `Tracker`, the interface of the player trackers run by `object_tracker`:

- `process` tracks a sequence of frames and appends one `track_frame` dict per input frame to `self.state`.
- `finalize` runs once after the last frame: the offline refinements over the whole clip configured in the parameters (`gta_link`, `interpolation`; [Refinement](#refinement)) replace `self.state` there.

GTA-Link embeds the output boxes while their frame is in memory, so `process` gets the frames as well (`inputs['frames']`, HWC uint8 RGB) and passes each to `_record`.

## Tracklet format

`tracker/tracklets.py`: the `BboxesData` tracklet format shared by `object_tracker` (writer), `osnet_reid` and `team_clustering` (readers).

`bboxes`: JSON `{frame_time_ms: [row, ...]}`, one row per box, coordinates normalised by the frame size:

```
[entity_id, team_id, game_section, x_center, y_bottom, x, y, w, h, score]
```

`x, y` is the top-left corner, `x_center, y_bottom` the foot point. `team_id` follows `TeamId`.

`meta_data`: JSON with `team_ids`, `player_ids` / `ref_ids` / `ball_ids` (the entity scheme of `data.compute_bboxes_meta`) and `video: {fps, h, w}`, the decoding rate and the frame size the boxes are normalised by.

`video_meta()` reads `video.h` / `video.w`, which `object_tracker` writes. `detector_h` / `detector_w` are read as a fallback: the readers used to look for them, which `object_tracker` never wrote, so they always fell back to 1080p.

## ByteTrack

`tracker/bytetrack.py`, class `ByteTrack` (BYTE):

- Matches the high-score detection boxes to the tracklets by motion similarity or appearance similarity.
- A Kalman filter predicts each tracklet's location in the next frame.
- Similarity is the IoU or the Re-ID feature distance between the predicted box and the detection box.
- A first matching, then a second matching between the unmatched tracklets and the low-score detection boxes, with the same motion similarity.
- Removes false positives without association.
- Detection by tracking: occluded objects are often detected correctly but with low scores. To reduce missed detections and keep trajectories persistent, all detection boxes are kept and associated.
- Location and motion similarity are accurate for short-range matching; appearance similarity (cosine similarity of Re-ID features, as in DeepSORT) helps long-range matching, e.g. after an occlusion.

## Deep-EIoU

`tracker/deep_eiou.py`: Deep-EIoU (Huang et al., "Iterative Scale-Up ExpansionIoU and Deep Features Association for Multi-Object Tracking in Sports", WACV-W 2024), re-implemented for SportVid. The upstream repository (hsiangwei0903/Deep-EIoU) has no license, so none of its code is used.

- Association compares a track's *last detection box* with the detections, both enlarged by the expansion scale (Expansion IoU), not a motion prediction. High-score detections are matched in two iterations with growing expansion (0.7, then 0.8); the IoU cost is fused with the cosine distance of the appearance embeddings (halved, gated by `appearance_thresh` and by `proximity_thresh` on the EIoU cost).
- Low-score detections (`track_low_thresh` < score < `track_high_thresh`) are matched to the tracks still unmatched by EIoU alone (expansion 0.5, cost <= 0.5); tracks lost in the first round take no part in the second iteration or this round.
- Unconfirmed tracks (a new track from a frame other than the first) are confirmed by a match in the next frame or removed; new tracks start from unmatched detections >= `new_track_thresh`.
- The constant-velocity Kalman filter (center x, y, width, height) is initiated on activation and corrected only when a lost track is re-found; no prediction step runs. Its box is used only to drop duplicate tracked / lost pairs (IoU > 0.85). Output boxes are the last detection boxes (`last_tlwh`).
- Expanded boxes grow by floor((2 e + 1) * size / 2) on each side, and IoU uses the inclusive pixel convention (+1 on widths and heights).
- The appearance embedding of a track is an exponential moving average (0.9) of its L2-normalised detection embeddings.

Class `DeepEIoU` puts this behind the `Tracker` interface (SportsMOT setting). Detections with score > `track_low_thresh` are embedded (`appearance.ReIDEncoder`); frames without detections skip the association, so tracks do not age there and no boxes are written for them (as upstream's `sport_track.py`). Output boxes are the last detection boxes, filtered by `min_box_area` only.

## Appearance embeddings

`tracker/appearance.py`, class `ReIDEncoder`: a torchreid model (OSNet-AIN by default) embedding boxes of an RGB frame.

Preprocessing as Deep-EIoU's SportsMOT embeddings and GTA-Link's `generate_tracklets.py`: a PIL crop of the RGB frame (boxes reaching outside the image are padded black), resize to 256x128 (224x224 for DeiT / ViT), ImageNet normalisation, no feature normalisation (the trackers L2-normalise). Resizing is a per-crop PIL op; ToTensor + Normalize run batched on the device.

## Refinement

`tracker/refine.py`: offline refinement of a finished player-track state (`Tracker.finalize`). Both steps work on top of any player tracker and are configured in its parameters (`gta_link` / `interpolation`, each with `enabled`).

- `GTALink`: GTA-Link (Sun et al., ACCV-W 2024, MIT, vendored in `third_party/gta_link`) splits tracklets whose appearance clusters into several identities and connects tracklets of the same identity. Optionally it cuts the split tracklets at crossings ([Crossing cuts](#crossing-cuts), `gta_link.cut`) and connects the pieces with the constrained re-linker ([Re-linking](#re-linking), `gta_link.relink`) instead of GTA-Link's connect step.
- `Interpolation`: linear interpolation of short gaps, re-implementing the behaviour of Deep-EIoU's `tools/sport_interpolation.py` (that repository has no license, so none of its code is used).

`GTALink` embeds every output box while its frame is in memory (`observe`), then splits and connects the tracklets over the whole clip (`refine`), as GTA-Link's `generate_tracklets.py` + `refine_tracklets.py`. Differences from upstream: the boxes come from the tracker state instead of a MOT file; output IDs are renumbered 1..N in sorted order and every score is 1 (upstream's `save_results`). The connect step (or the re-linker) always runs: upstream's `use_connect` switch is not offered. `spatial_factor` applies to GTA-Link's connect step only.

## Crossing cuts

`tracker/crossings.py`: cut player tracklets at crossings, the optional step between GTA-Link's split and connect (`refine.GTALink`, `gta_link.cut`).

Where two players cross, a tracklet can continue on the other player; GTA-Link's split only catches the swaps it sees in the appearance clusters. Two geometric rules cut every tracklet into pieces, which the connect step then joins again by appearance:

- *Overlap* (`iou`, `min_frames`): every overlap episode (IoU > `iou` with any other box in the frame) lasting at least `min_frames` frames ends the tracklet's piece at its start.
- *Neighbour change* (`near_iou`, off with `None`): the detector's NMS often drops one of two crossing players, so a crossing shows as a box vanishing next to the track instead of a long overlap. A tracklet is cut at frame f when a box that overlapped it (IoU > `near_iou`) in frame f-1 is gone in f, or when a box that was absent in f-1 overlaps it in f (a player re-emerging, or a new track). Both the tracklet and the re-emerging one are cut. The other box must stay absent for at least `min_absent` frames (after f-1, resp. before f), so a single dropped detection between two separated players does not count.

## Re-linking

`tracker/relink.py`: constrained re-linking of the pieces of a crossing cut, in place of GTA-Link's connect step (`refine.GTALink`, `gta_link.relink`).

GTA-Link's connect step (`gta_link.refine_tracklets.merge_tracklets`) is a greedy agglomerative clustering: the closest pair of tracklet groups by mean cosine distance merges first, as long as it is below a threshold and the two never share a frame. Its spatial check compares exit and entry points with the *whole image range* of all boxes (`spatial_factor` 1), so in practice it never rejects a pair.

`relink` keeps that clustering and adds:

- `team`: a cannot-link rule. Each piece's team is a K=2 KMeans on the pieces' mean embeddings; a group's team is the length-weighted vote of its pieces, and groups whose votes disagree confidently (margin >= `team_margin`) never merge.
- `reassign`: the greedy merge leaves mixed leftover groups (pieces of several players chained together) that share frames with every player's main group, so the no-overlap rule keeps their pieces out of it. The groups of at least `anchor_min_frames` frames stay as anchors, the others are dissolved, and each of their pieces joins the closest anchor it may join (`_reassign`).

With both off, `relink` gives exactly GTA-Link's connect step (whose spatial check never rejects at `spatial_factor` >= 1, and is not reproduced).

**Merge order and memory (`_agglomerate`, `_Candidates`).** An infeasible pair is out until one of the two groups changes, as in GTA-Link. Pushing every pair below the threshold on one heap, as GTA-Link does, takes memory and time quadratic in the number of groups (teammates' embeddings are close, so most pairs are below it: tens of millions of pairs for a 90-minute match). Here the heap holds one entry per group, the closest of its `_Candidates`; the merge order and result are the same, because the pairs come off in the same (distance, lower index, higher index) order and every distance comes from the same full-matrix product.

`_Candidates` holds the pairs of one group `i` (built at merge step `created`), sorted by (distance, partner), as a buffer of the next `size` entries refilled from a fresh distance row when it runs out. A pair is valid while its partner is alive and unchanged since `created` (`changed[j] <= created`); the group's own candidates are void once it changes, as its distances do. The initial candidates of group i are the pairs (i, j > i), the candidates after a merge every other group, as GTA-Link pushes them.

## Camera motion

`tracker/camera_motion.py`: camera motion between consecutive frames, estimated from the video and consumed by trackers.

Per frame t a homography `rel[t]` maps frame t pixels to frame t-1 pixels (`rel[0]` = identity); `ok[t]` says whether that step was estimated or is a guess (a failed estimate, e.g. at a scene cut). Trackers warp their state step by step (`step`) and map positions between two frames only across a short gap (`between`), so estimation errors do not pile up in one global plane. Only a whole-clip rule such as the ball tracker's decoy tracklets needs a common plane (`to_mosaic`: frame 0).

Estimation (`StepEstimator`, one frame at a time; `CameraMotionEstimator` wraps it for the object tracker):

- **Point pairs** from the background of the two frames. `features`: `klt` (default) tracks Shi-Tomasi corners of frame t-1 into frame t with pyramidal Lucas-Kanade optical flow and keeps a corner only if tracking it back lands within `fb_px` of where it started; `orb` matches ORB descriptors with Lowe's ratio test. The detections of each frame (grown by `box_margin`) are masked out, since players and the ball move on their own.
- **Model**, fitted with RANSAC. `model="auto"` (default) fits a similarity (pan, tilt, zoom, roll) and a homography and keeps the homography only if it explains clearly more pairs (`auto_margin`). `homography`, `affine` and `similarity` force one model (the first two fall back to a similarity). For a planar scene (the pitch) or a camera that only rotates and zooms, one homography is exact for the whole image.
- **Plausibility.** A step is accepted only with enough inliers (`min_inliers` and `min_inlier_share` of the pairs), the image corners moving by at most `max_step` of the image diagonal, a scale change of at most `max_scale_step` and no fold.
- **Failures.** If no model is accepted, the previous step is repeated once (a pan continues), else identity. These steps are flagged (`ok` False) so a tracker can widen its position uncertainty there.
- **Fixed or moving.** `mode`: `auto` (default) passes the motion on only if at least `moving_share` of the steps move the image corners by more than `static_px`, so a fixed camera gives the same result as no estimation; `on` always passes it; `off` skips the estimation.

Per-frame limits (`static_px`, `max_step`, `max_scale_step`) are given at 30 fps and scaled to the decoding rate.

Known limits: on-screen overlays (score bug, logos) that are numerous enough pull a step towards identity; a non-planar background (stands) seen from a translating camera is only approximated by a homography.

## Ball tracker

`tracker/ball_tracker.py`, class `BallTracker`.

Integration with SportVid:

- Frame-based parameters are given at `REFERENCE_FPS` (30) and scaled to the decoding rate (`scale_to_fps`). Below `min_fps` the tracker is not `usable`; `object_tracker` then writes the ball candidates untracked.
- The caller passes only ball-class detections (`detections`), in frame pixels; there is no class filter here.

There is at most one ball in play, so this is not multi-object tracking: per frame the ball detections are *candidates*, and the tracker picks at most one of them as the ball. It works on the full candidate list of the clip (post-hoc, after the frame loop), in two stages:

1. **Global linking**: short tracklets, decoy spots left out ([Decoy tracklets](#decoy-tracklets)), then one best path through them for the whole clip.
2. **Segment refinement**: per track segment a confidence-weighted RTS smoother validates the weak detections, finds kick corners and fills gaps.

Given the camera's motion it also handles a moving camera ([Ball tracking with a moving camera](#ball-tracking-with-a-moving-camera)).

Detection confidence is used throughout, so a weak false positive cannot hijack the track while the real ball is unseen:

- Gate: it grows by `gate_growth_px` per missed frame, but only in proportion to the candidate's confidence (0 at `min_conf`, full at `init_conf`). A weak candidate is only accepted near the prediction (`gate_px`), however long the ball has been missing.
- Kalman update: measurement noise `meas_px / conf`; a weak detection barely moves the filter.
- Weak candidates on the upper part of a player box (`tentative_skip_body`: head / torso clutter) start no tracklet; the ball is at the feet or in the air, rarely in front of a torso.

### Global linking

Association is solved for the whole clip instead of greedily frame by frame:

- **Tracklets**: short, unambiguous chains of candidates, each with its own constant-velocity Kalman filter (any number in parallel; every unclaimed candidate starts one, except weak ones on a player's upper body, `tentative_skip_body`). A candidate joins a chain inside the gate (`gate_px` + `gate_growth_px` per unseen frame, scaled by confidence; + `kick_vel_px` after a touch), greedily by its distance to the prediction. A chain ends after `tracklet_max_missed` unseen frames. Single weak detections (fewer than `min_tracklet_len` and none >= `init_conf`) are discarded.
- **One best path** through the tracklets (dynamic programming; tracklets on the path never overlap in time). Path score = sum of tracklet scores + link scores:
  - tracklet: `det_reward + log LR(conf)` per detection minus half its innovations' squared Mahalanobis distance; log LR(conf) = `lr_scale * (logit(conf) - logit(init_conf))`;
  - *continuation* (same segment, gap <= `link_max_gap`): A's forward prediction lands within `gate_px + gate_growth_px * gap` (capped at `reacquire_max_px`) of B's backward estimate at B's first frame; score `-miss_cost` per gap frame minus half their Mahalanobis distance. A may lose up to `link_trim_max` *weak* trailing detections that overlap B (a coasting chain that picked up clutter before the ball's next chain starts). Into a non-eligible (short, unconfirmed) B only where the prediction's position sigma <= `support_sigma_px`; otherwise clutter in the middle of a long gap would be inserted just for its detection reward;
  - *resume* (new segment, gap <= `resume_max_gap`): B starts within `reacquire_px` of where A ended (a ball at rest where it was lost) and A has no consistent continuation into B; score `-resume_cost`;
  - *restart* / path start (new segment, any gap): only for an *eligible* tracklet, i.e. at least `confirm_frames` detections that fit a constant-velocity line within `tentative_resid_px` RMS and either move (>= `min_move_px`) or are confident (mean conf >= `init_conf`); score `-birth_cost`.

A decoy or clutter chain only wins where it out-scores the ball, and a ball that reappears far away is picked up as soon as its chain is eligible (no growing re-acquisition radius).

### Segment refinement

Per track segment, a confidence-weighted Kalman (RTS) smoother runs over the whole segment; gaps of up to `max_gap` frames are filled from the smoothed path. With confident detections on both sides this is the straight-line (constant-velocity) motion between them. The smoothed position std is reported per frame as `ball_sigma`.

Kicks (sudden changes of direction) are allowed where there is evidence for them:

- **One-sided support**: at every detection the path predicted from the *earlier* detections alone (forward filter) and from the *later* ones alone (backward filter) are compared with it. A kick corner lies on both: the ball arrives along the old direction and leaves along the new one. Where both agree (`outlier_px`) and the arriving and leaving velocities differ by more than `corner_dv_px` (and significantly, given both filters' velocity uncertainty, so an unsettled estimate after a gap or at a segment end is no corner), the velocity is reset there and the path bends instead of cutting the corner. The significance test is `_CORNER_D2` (~2 sigma).
- **Players as a hint** (`player_hint`, off by default; the kick-corner test above finds kicks without players): a ball within `foot_reach` player box widths of a player's foot point may be kicked. The smoother resets the velocity there; the tracklets widen the gate after such a touch (`kick_vel_px` extra, and full growth while the ball is unseen even for weak candidates, since a kicked ball is blurred); and at the foot the later side's support alone is enough to keep a weak detection (the earlier side can overshoot when the ball was trapped out of sight).
- **Weak detections**: one (< `init_conf`) off the smoothed path (> `outlier_px`) is kept only if it is supported: by the later side and (the earlier side or a player's foot); at the end of a segment (no later detection within `max_gap`) by the earlier side. Anything else is dropped as a false positive and its frame treated as a gap. A supported weak detection is corroborated, so the final smoothing weights it as `init_conf`; gap fills follow the smoothed path, shifted to meet the kept detections on both sides.

### Decoy tracklets

A spot where the detector calls something "ball" that never moves (a cone, a spare ball, a marking) yields tracklets that stand still, and the more steadily it is detected, the longer they get. The path search rewards every detection, so a decoy seen in nearly every frame outscores the real ball's broken-up tracklets and the whole output sits on it.

Before the path search (`decoy_tracklets`, on by default; `_drop_decoys`), tracklets that stand still (90 % of their detections within `decoy_radius_px` of their median) and have >= `confirm_frames` detections are grouped by location, largest first. A group whose detections span `decoy_min_span` frames or more (first to last detection) and fill at least `decoy_min_share` of that span is a decoy spot; its tracklets, plus any tracklet whose detections all lie on a decoy spot, are left out of the path.

Only tracklets that stand still count, so a ball that keeps passing the same image spot (in play, it moves) is never a decoy. `decoy_min_span` (60 s at 30 fps) is far longer than any rest of a ball in play (a set piece), and the share keeps a spot where the ball rests now and then over a match (a corner arc, the penalty spot) from qualifying. Clips shorter than `decoy_min_span` are never filtered.

### Frame rate and motion model

Frame-based parameters are given at `REFERENCE_FPS` (30) and scaled to the processing rate `fps` (`object_tracker` passes its decoding rate, see `scale_to_fps`). With k = 30 / fps:

| Scaled as | Keys |
|---|---|
| durations in frames, / k | `tracklet_max_missed`, `link_max_gap`, `resume_max_gap`, `max_gap`, `decoy_min_span` |
| motion per frame (px / frame), * k | `gate_px`, `gate_growth_px`, `kick_vel_px`, `corner_dv_px`, `cam_fail_px` |
| acceleration per frame², * k² | `accel_px` |
| cost per frame, * k (constant cost per second) | `miss_cost` |
| not scaled | confidences; likelihood terms (`lr_scale`, `det_reward`, `*_cost` per event); distances that do not depend on the frame step (`outlier_px`, `reacquire_px`, `reacquire_max_px`, `min_move_px`, `support_sigma_px`, `decoy_radius_px`); shares (`decoy_min_share`); measurement noise (`meas_px`, `tentative_resid_px`); box fractions; counts of detections (`confirm_frames`, `min_tracklet_len`, `link_trim_max`: evidence, not durations); `min_fps` |

At 30 fps nothing changes.

Motion model (`_Motion`): constant velocity on the ball centre, state [x, y, vx, vy], one step per frame, with continuous white-noise acceleration, Q_n = q [[n³/3, n²/2], [n²/2, n]] per axis with q = accel_ref² · k³ = `accel_px`² / k (where `accel_px` is already scaled by k²). The noise injected per second does not depend on the frame rate, so the scaling is exact. Measurement noise: (`meas_px` / conf)². `vel_scale` k also scales the velocity priors (initial and kick variance, given in px / frame at 30 fps; `_KICK_VAR` releases the velocity at a kick).

### Ball tracking with a moving camera

If the caller passes a camera motion (`inputs["camera_motion"]`, a `CameraMotion` from [Camera motion](#camera-motion); `None` for a fixed camera), the tracker compensates it. All tracking geometry stays in the *current frame's* pixels, so every pixel parameter keeps its meaning however far the camera moves:

- every Kalman step (tracklets, the refinement's filters and smoother) predicts in the previous frame and maps the state into the next one: position through the homography, velocity and covariance through its Jacobian (the smoother uses the linearised step);
- comparisons across frames (continuation and resume links, the constant-velocity checks of new chains) map the earlier position into the later frame;
- a step whose estimate failed (`CameraMotion.ok`) adds `cam_fail_px`² to the position variance instead of trusting a guess;
- only the decoy rule needs one plane for the whole clip: frame 0's (the chained homographies, `CameraMotion.to_mosaic`), with `decoy_radius_px` converted by the local scale of that mapping. The chain drifts slowly, so a decoy seen across a long camera move may split into two spots.

### Output

One dict per frame:

```python
{
    "frame_id": int,
    "ball_box": np.ndarray (4,) tlwh | None,
    "ball_score": float,           # detection confidence; 0 when interpolated / missing
    "ball_segment": int,           # track segment (a restart or resume starts a new one); -1 if none
    "ball_status": "detected" | "interpolated" | "none",
    "ball_sigma": float | None,    # smoothed position std (px); None if no ball
}
```

## Open TODOs

- `object_tracker.py` › `ObjectTracker.call`, video decoding: batch decoding with a `VideoBatcher` for mini-batch inference.
- `object_tracker.py` › `ObjectTracker.call`, output `meta_dict["team_ids"]`: the team/role assignment assumes team sports. Make it sport-agnostic.
