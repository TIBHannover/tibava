# Lens calibration (`inference_ray/calib/`)

Self-calibration of a static camera's lens distortion from the pitch markings, used by the `calibration_lens_solve` plugin. Code: `inference_ray/src/inference_ray/calib/`.

A prior-free solver: an angular-polynomial lens and one plane homography fitted to the markings detected around the projection of the clicked keypoints, re-detected each round with the better lens. Not included: the camera geometry and goal frames, per-marking weights, the detector guide and the lens check.

| Module | Contents |
|---|---|
| `lens` | `AngularLensModel` (`r_u = tan(undist_poly(r_d))`) and the `PinholeLens` the rounds start from |
| `camera` | pinhole camera + lens, `CameraModel` |
| `pitch` | the soccer pitch model and its markings as lines / conics |
| `detection` | white marking points found perpendicular to the projected markings |
| `pose` | focal length and pose from the clicks under any lens |
| `solver` | the anchored lens fit, the rounds (`self_calibrate`) and the physical gauge |

## Frames and pixels

- Pitch frame, used throughout: metres, origin at the center mark, x along the pitch, y down in the schematic, z down. `pitch.corner_to_pitch` converts from SportVid's frame (origin at the lower-left corner, y up).
- Pixels: content-frame px with pixel centers at integers (OpenCV).
- Projection chain of `camera.CameraModel`: ground (pitch metres) → pinhole → undistorted px → distort → content px → offset → frame px. `f` / `pp` are the focal length and principal point of the *undistorted* image, `R` / `C` the world (pitch) → camera rotation and the camera center in the pitch frame.

## Lens models

`lens.py`: both models share `K`, `K_new`, `size`, `size_new`, `meta`, `undistort_points`, `distort_points` and `max_ray_angle`. `K_new` / `size_new` describe the undistorted pinhole canvas.

## Marking detection

`detection.detect_line_points`: points on the white pitch markings, found perpendicular to the projected model polylines. A marking needs >= 12 points spanning `min_span_px`.

- The search runs `search_px` either side of the projection. With `search_m`, it runs that many pitch metres instead, converted to px at each point and clipped to `[search_px, max_search_px]`: wide in the near field, where a guide pose fitted to far-away keypoints can be tens of px off, and narrow at the horizon, where neighbouring markings are only a few px apart.
- `nearest` (implied by `search_m`): take the strong ridge nearest the projection instead of the brightest one. Where several painted lines run close together (pitches carrying more than one set of markings), the brightest is often a neighbour.

## Pose

`pose.py`: focal length and pose of a static camera from clicked pitch keypoints. Initialised from a homography of the undistorted points with a plane decomposition (`decompose`), then a robust fit of f, rotation and camera center from several start focal lengths; `fit_raw` refines it in raw frame px through any lens.

`decompose`: the overall sign of a plane-homography decomposition is ambiguous; it is chosen so that the given ground points lie in front of the camera (the pitch origin itself may be behind it).

## Solver

`solver.py`. The lens is an angular polynomial, `r_u = tan(p(r_d))`, with `r` the radius from the content center divided by the content width.

### Anchored fit

`fit_angular_lens_anchored` fits the polynomial's shape and one plane homography (pitch → undistorted image) jointly, so that every detected marking point, undistorted, lies on its pitch marking mapped into the image (point-line distance for lines, Sampson distance to the conic for circles), with the clicks pinning the homography. The constant and linear coefficients stay fixed: the linear one only sets the overall zoom, which the focal length absorbs.

Inputs:

- `elements`: `(name, content px (N, 2), geometry)` per marking, geometry a homogeneous pitch line `(3,)` or a circle conic `(3, 3)` in pitch metres (`element_geometry`).
- `keypoints`: clicked `(content px, pitch xy)`; they initialise the homography and enter the cost with `keypoint_weight`.
- `init_poly` (`poly_from_lens`): both the start and the weak prior; its linear coefficient fixes the free zoom.
- `canvas`: `(f, (W, H))` of the undistorted image, the guide lens's: the zoom is the guide's.

Outlier rule: a marking whose median residual exceeds `outlier_px` under the initial lens, with the homography fitted to the keypoints and all markings, is dropped first. It is painted elsewhere than the pitch model puts it, and a straight line in the wrong place would bend the lens to compensate.

### Self-calibration rounds

`self_calibrate` builds a lens from the clicks `raw` (frame px) of the keypoints `pitch_xy` (pitch frame), the pitch model and the markings painted in `frames` (static camera, content region `rect`).

Round 1 starts from a pinhole (f = half the content width). Each round fits f + pose under the current lens, detects the markings around that projection and refits the lens; the next round searches around the new lens. A pinhole guide misses the curved outer lines and makes them look misplaced, so round 1 keeps markings up to `first_round_outlier_px` off and later rounds apply `outlier_px` under the current lens.

It stops after `rounds` or once the detected marking points stop growing, and returns the round whose lens fits the most marking points within `outlier_px` (`_round_score`), not necessarily the last: a round can lose markings the previous one fitted.

### Physical gauge

`physical_gauge` moves the zoom into the lens once a pose fit has measured the focal length, so the lens's angles and `K_new` are physical.

The anchored fit fixes the zoom as a gauge: its `tan(undist_poly(r))` is the physical `tan(angle)` divided by `s = K_new f / f`. This moves `s` into the lens (`undist_poly(r) -> arctan(s tan(undist_poly(r)))`) and the canvas focal becomes `f`; every canvas pixel keeps its ray. The new `undist_poly` is a refit, `extra_degree` higher, weighted by `1 / cos²` (canvas px per radian); `dist_poly` is refitted as its inverse with degree `inverse_degree` up to the content corner.

`r_valid` (SportVid addition, see [Valid region](#valid-region)): when the lens folds back or reaches the angle limit inside the frame, both fits and the statistics stop at this radius (normalised like `r_d`), where the mapping is still one-to-one; past it nothing is mapped.

### Valid region

`valid_region`: where `lens` maps image radius to ray angle one-to-one, up to the first radius at which the angle stops growing or reaches `max_ray_deg`. With markings only in part of the image, the polynomial is extrapolated elsewhere and can fold back or run towards 90° inside the frame, typically in the corners; points past this radius can't be mapped. `radius` is normalised like `r_d`, by `K`'s focal length; `kind` is `fold` or `steep`.

## Plugin `calibration_lens_solve`

`plugins/calibration_lens_solve.py`: self-calibrates from clicked pitch keypoints and the painted markings, and returns the lens in physical units as JSON, with the solver rounds, the pose fit under the lens and the frames used.

When the solver finds no usable lens, the JSON carries `failure` (`{"type", "message"}`) instead of a lens. The solver's `ValueError`s are its "no usable lens from this input" outcomes (no markings found, no physical pose, a lens that constrains too little, …). They are reported as a result, not raised: the backend task falls back to a fit without lens correction and tells the user why, and a raised error would mark the plugin run as failed while that fallback still runs.

## Plugin `calibration_static_dlt`

`plugins/calibration_static_dlt.py`: a homography from point correspondences (`cv2.findHomography`, RANSAC).

### Open TODOs

- `CalibrationStaticDLT.call`, before `cv2.findHomography`: reject degenerate point correspondences: points tightly clustered, a near-colinear / line-like distribution, a convex hull area too small, too many points in a narrow strip.
- `CalibrationStaticDLT.call`, output: return a validity flag with the homography, so a matrix that failed the checks isn't used for projection. This is the start of the "uncalibrated" fallback mode (pipeline stage 2).
