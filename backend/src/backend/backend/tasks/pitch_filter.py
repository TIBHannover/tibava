import json
import logging
from collections import defaultdict
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
from django.db import transaction

from backend.models import CalibrationAssets, PluginRun, PluginRunResult
from backend.plugin_manager import PluginManager
from backend.utils.lens import apply_homography, undistort_with_snapshot
from backend.utils.task import Task, TaskFailure
from data import DataManager, compute_bboxes_meta

# TeamId of the tracklet format (inference_ray plugins/tracker/tracklets.py)
TEAM_BALL = 0
TEAM_BYSTANDER = 1
TEAM_REFEREE = 2
UNTRACKED_ID = 0  # entity id of the ball and of untracked detections

ACTION_BYSTANDER = "bystander"
ACTION_REMOVE = "remove"

MIN_PLAY_AREA_M2 = 1.0  # smaller: clicks on one line
MAX_CLICK_BEYOND_PITCH = 1.0  # in pitch lengths / widths; farther: a video click near the horizon
SPACE_PITCH = "pitch"  # pitch_limiter clicked on the pitch model
SPACE_VIDEO = "video"  # pitch_limiter clicked on the video


def off_pitch_tracks(
    bboxes: Dict[str, list],
    homography: Sequence[Sequence[float]],
    lens_intrinsics: Optional[Dict],
    field_length: float,
    field_width: float,
    margin_m: float,
    min_outside_fraction: float,
    play_area: Optional[Sequence[Tuple[float, float]]] = None,
) -> Tuple[set, Dict[int, Tuple[int, int]]]:
    """Track ids whose foot points lie outside the pitch (widened by ``margin_m``) in at least
    ``min_outside_fraction`` of the boxes that project, and ``{track_id: (outside, projected)}`` of every track.

    A ``play_area`` (hull in metres, ``play_area_hull``) replaces the pitch.

    Foot points are undistorted with the calibration's lens snapshot when the homography was fitted on undistorted
    points, as in kpi_computation; one beyond the lens model's valid range (NaN) counts neither way. 
    The ball, untracked detections and the referees are not judged. """
    lo_x, hi_x = -margin_m / field_length, 1.0 + margin_m / field_length
    lo_y, hi_y = -margin_m / field_width, 1.0 + margin_m / field_width
    counts = defaultdict(lambda: [0, 0])  # tid -> [outside, projected]
    for rows in bboxes.values():
        rows = [r for r in rows if int(r[0]) != UNTRACKED_ID and int(r[1]) not in (TEAM_BALL, TEAM_REFEREE)]
        if not rows:
            continue
        feet = undistort_with_snapshot([[r[3], r[4]] for r in rows], lens_intrinsics)
        valid = np.isfinite(feet).all(axis=1)
        pitch = np.full_like(feet, np.nan)
        if valid.any():
            pitch[valid] = apply_homography(homography, feet[valid])
        for r, (x, y) in zip(rows, pitch):
            if not (np.isfinite(x) and np.isfinite(y)):
                continue
            c = counts[int(r[0])]
            c[1] += 1
            if play_area is not None:
                inside = in_convex_hull(play_area, x * field_length, y * field_width, margin_m)
            else:
                inside = lo_x <= x <= hi_x and lo_y <= y <= hi_y
            if not inside:
                c[0] += 1
    stats = {tid: (c[0], c[1]) for tid, c in counts.items()}
    off = {tid for tid, (outside, projected) in stats.items() if projected and outside >= min_outside_fraction * projected}
    return off, stats


def apply_pitch_filter(bboxes: Dict[str, list], off: set, action: str) -> Dict[str, list]:
    """The tracklets with the ``off`` tracks relabelled as bystanders, or removed."""
    out = {}
    for key, rows in bboxes.items():
        new_rows = []
        for r in rows:
            if int(r[0]) in off:
                if action == ACTION_REMOVE:
                    continue
                r = [r[0], TEAM_BYSTANDER, *r[2:]]
            new_rows.append(r)
        out[key] = new_rows
    return out


def compute_convex_hull(pitch_limiter: list[tuple[float,float]]):
    """ Computes the convex hull based on the pitch limiter points provided. 
        This fn uses the `Graham scan`, see: https://en.wikipedia.org/wiki/Graham_scan.
        Inputs: 
            - pitch_limiter: [(x1,y1), (x2,y2), ... (xn,yn)], in metres on the pitch (see `play_area_hull`)
        Outputs:
            - hull: an ordered list of vertices, going around the polygon without crossing itself (counter-clockwise).
                    use something similar to cv2.fillPoly(img, [pts], color) to render it on the img.
    """
    
    # Check if enough points
    if len(pitch_limiter) < 3: raise ValueError("Computation of a convex hull requires at least 3 coordinate points.")
    
    from functools import cmp_to_key
    
    def next_to_top(stack):
        """ Return item one entry below the top of the stack, w/o changing the stack. """
        return stack[-2]
    
    def top(stack):
        """ Return top-most item of the stack, w/o changing the stack. """
        return stack[-1]
    
    def cmp_3(p0: tuple[float, float], p1: tuple[float, float], p2: tuple[float, float]):
        """ Determine whether three points constitute a "left turn" or a "right turn".
            Returns ccw > 0 if three points make a counter-clockwise turn,
            ccw < 0 if clockwise, and ccw = 0 if points are collinear.
        
            Actual angles are not required, we use simple arithmetic only.
            For three points p_1=(x_1,y_1), p_2=(x_2,y_2) and p_3=(x_3,y_3), 
            compute the z-coordinate of the cross product of two vectors P_1*P_2, P_1*P_3.
            
            p0 = e.g. the pivot element
            p1 = next-to-top element
            p2 = top element
        """
        return (p1[0] - p0[0]) * (p2[1] - p0[1]) - (p1[1] - p0[1]) * (p2[0] - p0[0])
    
    def cmp_2(a: tuple[float, float], b: tuple[float, float]):
        cmp_val = (b[0] - pivot[0]) * (a[1] - pivot[1]) - (b[1] - pivot[1]) * (a[0] - pivot[0])
        if cmp_val > 0: return 1
        if cmp_val < 0: return -1
        
        pa = (pivot[0] - a[0])**2 + (pivot[1] - a[1])**2
        pb = (pivot[0] - b[0])**2 + (pivot[1] - b[1])**2
        
        if pa > pb: return 1
        if pb > pa: return -1
        return 0
    
    pivot = min(pitch_limiter, key=lambda p: (p[1], p[0]))  # find lowest y-coord & leftmost pt
    points = [p for p in pitch_limiter if p != pivot]  # rest
    points = sorted(points, key=cmp_to_key(cmp_2)) # sorted points by polar angle with p_0
    hull = [pivot] # the stack that stores the points of the convex hull
    
    # Set of points must be sorted in increasing order of the angle they 
    # and the pivot point make with the x-axis.
    for p in points: # considers each of the points in the sorted array in sequence.
        while len(hull) > 1: # requires at least two elements in the stack
            # For each new point: look at next_to_top -> top -> p
            cmp_val = cmp_3(next_to_top(hull), top(hull), p)
            # logic to decide if a point is popped...
            if cmp_val > 0: # left-turn / ccw
                break
            # right-turn / cw or tie / colinear: top lies inside hull; remove it and check again with new top
            hull.pop()
        # always add point
        hull.append(p)
    
    # Check colinearity
    if len(hull) < 3: raise ValueError("The convex hull contains less than 3 non-colinear points.")

    return hull


def parse_clicks(points: Sequence[Dict]) -> np.ndarray:
    """``[{"x": .., "y": ..}, ...]`` as an (n, 2) array."""
    out = np.array([(float(p["x"]), float(p["y"])) for p in points], dtype=np.float64).reshape(-1, 2)
    bad = np.flatnonzero(~np.isfinite(out).all(axis=1))
    if bad.size:
        raise ValueError(f"Pitch limiter point {int(bad[0]) + 1} is not a finite number.")
    return out


def video_clicks_to_pitch(
    points_rel: np.ndarray,
    homography: Sequence[Sequence[float]],
    lens_intrinsics: Optional[Dict],
    max_beyond_pitch: float = MAX_CLICK_BEYOND_PITCH,
) -> np.ndarray:
    """Video clicks (``videoCoordsRel``, on the ground) projected like the foot points: undistorted, then the
    homography. Raises ValueError for a click outside the frame or lens range, above the horizon or far off the
    pitch."""
    points_rel = np.asarray(points_rel, dtype=np.float64).reshape(-1, 2)
    for i, (x, y) in enumerate(points_rel):
        if not (0.0 <= x <= 1.0 and 0.0 <= y <= 1.0):
            raise ValueError(f"Pitch limiter point {i + 1} lies outside the video frame.")
    undistorted = undistort_with_snapshot(points_rel, lens_intrinsics)
    H = np.asarray(homography, dtype=np.float64)
    # sign of w on the pitch side of the horizon: at the image of the pitch centre, w = 1 / q[2]
    in_front = np.sign(np.linalg.solve(H, [0.5, 0.5, 1.0])[2])
    for i, p in enumerate(undistorted):
        if not np.isfinite(p).all():
            raise ValueError(f"Pitch limiter point {i + 1} lies beyond the lens model's valid range.")
        x, y, w = H @ [p[0], p[1], 1.0]
        if np.sign(w) != in_front:
            raise ValueError(f"Pitch limiter point {i + 1} lies on or above the horizon, not on the ground.")
        px, py = x / w, y / w
        if not (-max_beyond_pitch <= px <= 1.0 + max_beyond_pitch and -max_beyond_pitch <= py <= 1.0 + max_beyond_pitch):
            raise ValueError(
                f"Pitch limiter point {i + 1} projects to ({px:.2f}, {py:.2f}) pitch lengths / widths, far off the "
                f"pitch (near the horizon?)."
            )
    return apply_homography(H, undistorted)


def play_area_hull(points_rel: np.ndarray, field_length: float, field_width: float) -> List[Tuple[float, float]]:
    """Convex hull in metres of points in relative pitch coordinates (pitch-model clicks, or video clicks after
    ``video_clicks_to_pitch``; on the pitch, since lens distortion bends lines in the video). Raises ValueError
    for fewer than 3 points or an area below ``MIN_PLAY_AREA_M2``."""
    points = [(float(x) * field_length, float(y) * field_width) for x, y in np.asarray(points_rel).reshape(-1, 2)]
    hull = compute_convex_hull(points)
    area = 0.5 * abs(sum(ax * by - bx * ay for (ax, ay), (bx, by) in zip(hull, hull[1:] + hull[:1])))
    if area < MIN_PLAY_AREA_M2:
        raise ValueError(f"The points span only {area:.2f} m^2, they lie (nearly) on one line.")
    return hull


def in_convex_hull(hull: Sequence[Tuple[float, float]], x: float, y: float, margin: float = 0.0) -> bool:
    """Whether (x, y) lies in the counter-clockwise ``hull`` with each edge pushed out by ``margin``."""
    for (ax, ay), (bx, by) in zip(hull, list(hull[1:]) + [hull[0]]):
        cross = (bx - ax) * (y - ay) - (by - ay) * (x - ax)
        if cross < -margin * float(np.hypot(bx - ax, by - ay)):
            return False
    return True


@PluginManager.export_plugin("pitch_filter")
class PitchFilter(Task):
    """Post-processing of an object_tracker run: the tracks that stay off the pitch (spectators, coaches,
    substitutes) become bystanders, or are removed. Runs in the backend; no Ray plugin.

    Every box's foot point goes through the calibration asset's active homography onto the pitch (the video's
    ``field_length`` x ``field_width``, 105 x 68 m if unset). 
    A track is off the pitch when at least ``min_outside_fraction`` of its foot points lie more than ``margin_m`` 
    outside the touch / goal lines, so a player who leaves the pitch for a throw-in stays a player. 
    A ``pitch_limiter`` (clicks on the pitch model or the video) replaces the touch / goal lines by their convex hull. 
    The result is a tracklets result ("bboxes", BBOXES) of this run in the object_tracker format; 
    team_clustering takes this run as its ``object_tracker_id`` and skips the bystander tracks.
    """

    def __init__(self):
        self.config = {"output_path": "/predictions/"}

    def __call__(
        self,
        parameters: Dict,
        plugin_run: PluginRun = None,
        dry_run: bool = False,
        **kwargs
    ):
        manager = DataManager(self.config["output_path"])
        object_tracker_id = parameters.get("object_tracker_id")
        source_run = PluginRun.objects.get(id=object_tracker_id)
        if plugin_run is not None:
            plugin_run.source_plugin_run = source_run
            plugin_run.save()

        prr = PluginRunResult.objects.filter(
            plugin_run_id=object_tracker_id, type=PluginRunResult.TYPE_BBOXES
        ).first()
        if prr is None:
            raise ValueError(f"No tracklets (TYPE_BBOXES) found for plugin run {object_tracker_id}.")
        tracklets = manager.load(prr.data_id)
        if tracklets is None:
            raise ValueError(f"Could not load BBOXES for plugin run {object_tracker_id}.")
        with tracklets:
            bboxes = json.loads(tracklets.bboxes)
            meta_data = tracklets.meta_data

        calibration_db = CalibrationAssets.objects.get(id=parameters.get("calibration_id"))
        if calibration_db.active_calibration_id is None:
            raise TaskFailure(
                "calibration_not_computed",
                "The calibration has no computed homography yet; run a calibration on it first",
                calibration_id=calibration_db.id.hex,
            )
        video_db = source_run.video or calibration_db.video
        field_length = (video_db.field_length if video_db else None) or 105.0
        field_width = (video_db.field_width if video_db else None) or 68.0

        margin_m = float(parameters.get("margin_m", 3.0))
        action = parameters.get("action", ACTION_BYSTANDER)
        play_area = None
        if parameters.get("pitch_limiter"):
            clicks = parameters["pitch_limiter"]
            space = parameters.get("pitch_limiter_space", SPACE_PITCH)
            try:
                points = parse_clicks(clicks)
                if space == SPACE_VIDEO:
                    points = video_clicks_to_pitch(
                        points, calibration_db.homography_matrix, calibration_db.lens_intrinsics
                    )
            except ValueError as e:
                raise TaskFailure("pitch_limiter_not_on_pitch", str(e), count=len(clicks), space=space)
            try:
                play_area = play_area_hull(points, field_length, field_width)
            except ValueError as e:
                raise TaskFailure(
                    "invalid_pitch_limiter",
                    f"The play area needs at least 3 pitch points that are not on one line: {e}",
                    count=len(clicks), space=space,
                )
        off, stats = off_pitch_tracks(
            bboxes, calibration_db.homography_matrix, calibration_db.lens_intrinsics, field_length, field_width,
            margin_m, float(parameters.get("min_outside_fraction", 0.5)), play_area,
        )
        filtered = apply_pitch_filter(bboxes, off, action)
        n_boxes = sum(stats[tid][1] for tid in off)
        logging.info(
            f"pitch_filter: {len(off)} of {len(stats)} tracks off "
            f"{f'the play area ({len(play_area)} corners)' if play_area else 'the pitch'} ({field_length} x {field_width} m, "
            f"margin {margin_m} m) -> {action}, {n_boxes} boxes; tracks {sorted(off)}"
        )

        if plugin_run is not None:
            plugin_run.progress = 0.9
            plugin_run.save()

        if dry_run or plugin_run is None:
            logging.warning("dry_run or plugin_run is None")
            return {}

        with transaction.atomic():
            # the entity meta follows the new team ids; the rest (video: fps, h, w) is kept
            meta = {**json.loads(meta_data or "{}"), **compute_bboxes_meta(filtered)}
            with manager.create_data("BboxesData") as out:
                out.bboxes = json.dumps(filtered)
                out.meta_data = json.dumps(meta)
            plugin_run_result_db = PluginRunResult.objects.create(
                plugin_run=plugin_run,
                data_id=out.id,
                name="bboxes",
                type=PluginRunResult.TYPE_BBOXES,
            )
        plugin_run.progress = 1.0
        plugin_run.save()
        return {
            "plugin_run": plugin_run.id.hex,
            "plugin_run_results": [plugin_run_result_db.id.hex],
            "data": {"tracklets": out.id, "off_pitch_tracks": sorted(off)},
        }
