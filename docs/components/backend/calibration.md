# Calibration, lenses and projection (backend)

The backend side of camera calibration: calibration assets and their calibrations, lens snapshots, metric pitch models, video ↔ pitch projection and the pitch filter. Code: `backend/src/backend/backend/` (`models.py`, `utils/lens.py`, `utils/pitch.py`, `utils/projection.py`, `tasks/calibration_*.py`, `tasks/pitch_filter.py`). The solver itself is in [inference/calibration.md](../inference/calibration.md).

## Calibrations

`models.Calibration`: one calibration of a `CalibrationAssets`, as computed by one plugin run. The asset holds the clicked points; each run over it (DLT+RANSAC with or without a lens profile, or with a lens solved from the video) fits its own homography from them. Keeping them all is what lets the user compare the variants and pick one, instead of only ever seeing the last run's result.

- The asset's `active_calibration` is the calibration that the asset's four mirrored fields (homography, lens, …) come from, i.e. the one everything downstream (the overlay, KPI computation, position data) works with. Every run over the asset adds one and makes it the active one; the user can switch back (`views/calibration_assets.py`, `CalibrationActivate`). Switching is a pure pick: results already computed with another calibration keep what they were computed with.
- `lens_notice`: set when the homography was fitted on the raw (not undistorted) clicks because no lens could be used. It says why, as `{"type", "message", "details"}` (the shape of `PluginRun.failure_reason`, so the frontend translates both alike), and is shown to the user as a hint that the calibration is probably less precise. Null with a lens.
- The picker's listing leaves out the homography and the full lens snapshot: of all the calibrations of an asset only the active one is applied, and it is mirrored onto the asset itself.
- When the marker set of an asset changes, any previously computed homography no longer corresponds to it, so the DLT / lens solver run is invalidated and has to be run again.

### Annotated frames

`PointCorrespondence.time` (ms): the video time the object was clicked at. An asset may be annotated on several frames: one row per (object, annotated frame), plus one row with no clicks for an object that was never placed. Null for assets annotated before frames were recorded, and for those unplaced rows.

All frames' clicks are pooled into one homography fit (`tasks/calibration_static_dlt.py`), so a marker hidden behind a player in one frame can be placed in another. That only holds for a camera that does not move between the annotated frames; with a pan or a zoom in between, every frame would need its own homography. Repeated clicks of the same marker average out click noise, but they are one point on the pitch: a homography needs 4 distinct points in general position, which is what the minimum counts.

The overlay (`CalibrationAssetsOverlay`) reports an object annotated on several frames once (keyed by name, as the frontend matches it), since all its rows share the pitch position it projects.

## Lens solve

`tasks/calibration_lens_solve.py`, class `CalibrationLensSolve`: the static DLT calibration with the lens chosen in this order:

1. the video's lens profile, when the user picked one (exactly as `calibration_static_dlt`);
2. otherwise a lens self-calibrated from the same clicks and the painted pitch markings (`inference_ray/calib`, a prior-free distortion solver). It wants a soccer calibration asset of markers on a camera classified as static: the markings are detected in frames sampled across the video. The lens is stored on the calibration (`lens_intrinsics`, model `angular`) and the homography is fitted on the clicks undistorted with it;
3. when no usable lens can be solved (whatever the solver needs and doesn't get, or a solved lens that leaves too few clicks inside its valid range), a plain DLT+RANSAC fit on the raw clicks, i.e. a pinhole camera without lens correction. The run still succeeds, but the calibration carries a `lens_notice` with the reason, so the user is told that no undistortion was applied.

That is what lets the frontend pick this plugin for every video without a lens profile (`usePluginParams.js`, `calibrationParams`): whether the solver can run on it is decided here.

`lens_unusable()` (the fallback): a failed analyser call has already marked the run `ERROR` (its status is polled from the analyser) and may have recorded a `failure_reason` (e.g. `analyser_timeout`). The run carries on, so it is put back to `RUNNING` and that reason becomes the notice instead. A run deleted meanwhile is cancelled, not fallen back, and a lens profile the user picked is not dropped silently either: then the run fails as in the plain DLT.

Every run keeps its own calibration, so the variants (with a lens profile, with a solved lens, with none) can be compared and switched between afterwards.

## Lens snapshot

`utils/lens.py`: Gyroflow lens profiles (OpenCV fisheye model, k1..k4) and lenses self-calibrated from the pitch markings (angular polynomial). Everything works on the relative video coordinates ([0, 1] × [0, 1]) used by calibration point correspondences and tracker outputs.

A lens is stored as an intrinsics *snapshot* (a dict, `CalibrationAssets.lens_intrinsics`) at the video resolution:

| Key | Meaning |
|---|---|
| `model` | `"opencv_fisheye"` or `"angular"` |
| `width`, `height` | the video resolution the matrices are in |
| `camera_matrix` | K of the distorted video frame, px |
| `camera_matrix_undistorted` | K of the ideal pinhole image the points are undistorted into, px (optional, defaults to `camera_matrix`). Undistorted points are returned relative to `width` × `height` in that image, so they may lie outside [0, 1] |
| `distortion_coeffs` | `opencv_fisheye`: k1..k4, `theta_d = theta (1 + k1 theta² + … + k4 theta⁸)` |
| `content_rect_rel` | optional `(x0, y0, w, h)` of the frame region without black bars, relative to the frame; the lens is only defined there |
| `undist_poly` / `dist_poly` | `angular`: descending coefficients, no constant term; `r_u = tan(undist_poly(r_d))` and its fitted inverse `r_d = dist_poly(arctan(r_u))`, radii normalised by `camera_matrix` / `camera_matrix_undistorted` (sskit / SoccerNet SynLoc convention) |
| `valid_radius` / `max_ray_angle` | `angular`, optional: past these the polynomial isn't one-to-one |

`undistort_with_snapshot` / `distort_with_snapshot` dispatch on `model`. Points the model cannot map (rays at or beyond 90°, or past the radius where the polynomial folds back) come back as NaN. `undistort_points_rel` is equivalent to `cv2.fisheye.undistortPoints(pts, K, D, P=new_camera_matrix or K)` on pixel coordinates.

`angular_snapshot()`: the solver works on the decoded frame's content region (no black bars) with pixel centres at integers and centres its undistorted canvas on a larger image. The snapshot moves both matrices to whole-frame pixels with the frame edge at 0 (relative video coordinates times the resolution), and centres the undistorted image on the content centre, so undistorted relative coordinates stay close to the video frame.

### Recording modes

`mode_intrinsics()`: K of a recording mode at the video resolution, as Gyroflow models GoPro modes:

1. the video frame has the calibrated frame's pixel scale across the full width; a different aspect ratio crops rows (wider video) or extends them beyond the calibrated frame (taller video; the fisheye polynomial is extrapolated there);
2. an EIS crop is a zoom about the frame centre (f / crop).

The distortion coefficients are defined on the ray angle and stay unchanged.

`recording_modes()`: the EIS crops a video may have been recorded with under a Gyroflow profile. `listed`: the calibration or an entry of the video's aspect ratio has this crop; otherwise it is borrowed from another aspect ratio, or from a digital-lens entry (e.g. GoPro HyperView, whose stretch can't be modelled, but whose EIS crop is the same stabilisation). Crop 1.0 (as calibrated) is always included.

## Pitch models

`utils/pitch.py`: metric pitch models for the calibration templates. The frontend templates (`frontend/src/stores/calibration_asset.js`) give every keypoint a position relative to the playing area, drawn for one reference size (105 × 68 m for soccer). Markings of fixed size (penalty and goal areas, penalty mark, circles) only sit at those relative positions on a pitch of exactly that size, so here every keypoint is computed in metres from its name, for the actual pitch size.

Frame: metres, origin at the template's relative (0, 0) corner, x along the length (goal line to goal line), y along the width, "top" at y = width; i.e. relative template coordinates times (length, width). Sports played on standardised courts (handball 40 × 20 m, basketball 28 × 15 m) have no model: there the relative template position times the court size is already metric.

`resolve_keypoint()` returns None if the sport has no model, the pitch can't carry its markings, or no keypoint matches. The name decides; the template position must agree with it at the reference size. A name that doesn't (unknown, or a template typo) is matched by its template position alone.

## Projection

`utils/projection.py`: projection between the video and the pitch through a calibration: its homography (relative undistorted video coordinates → relative pitch coordinates, `CalibrationAssets.homography_matrix`) and lens (`lens_intrinsics`, [Lens snapshot](#lens-snapshot)). The frontend renders the results and does no geometry of its own.

Points that can't be mapped come back as NaN: beyond the lens's valid range, behind the camera or beyond the horizon (pitch → video), or outside the frame's content region, where the lens isn't defined.

## Pitch filter

`tasks/pitch_filter.py`, class `PitchFilter`: post-processing of an `object_tracker` run. The tracks that stay off the pitch (spectators, coaches, substitutes) become bystanders, or are removed. Runs in the backend; no Ray plugin.

Every box's foot point goes through the calibration asset's active homography onto the pitch (the video's `field_length` × `field_width`, 105 × 68 m if unset). A track is off the pitch when at least `min_outside_fraction` of its foot points lie more than `margin_m` outside the touch / goal lines, so a player who leaves the pitch for a throw-in stays a player. Foot points are undistorted with the calibration's lens snapshot when the homography was fitted on undistorted points, as in `kpi_computation`; one beyond the lens model's valid range (NaN) counts neither way. The ball, untracked detections and the referees are not judged.

The result is a tracklets result (`"bboxes"`, `BBOXES`) of this run in the `object_tracker` format; `team_clustering` takes this run as its `object_tracker_id` and skips the bystander tracks.

## Open TODOs

- `utils/lens.py` › `EIS_MODE_NAMES`: only the labels of stabilisation modes are GoPro-specific. Profiles come from the Gyroflow database for all makers and every maker's EIS crop is applied, but `EIS_MODE_NAMES` only names GoPro's Gyroflow suffixes (`hseis`, `hsboost`, …), so other makers' modes show as "crop 0.8". Add their suffixes if the labels matter.
