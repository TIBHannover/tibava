"""Kalman ball tracker (inference_ray/plugins/tracker/ball_tracker.py).

Per frame the ball detector reports candidates. The tracker picks at most one of them as the ball, links them into
one path for the whole clip, fills short gaps and compensates the camera's motion (the algorithm is described in
the module docstring of ball_tracker.py). These tests feed it synthetic clips with known true positions
(tests/plugins/ball_clips.py), so the assertions compare the output path with the truth.

Its backend parameters are tested in test_object_tracker_params.py, the camera motion estimate in
test_camera_motion.py.
"""
import logging

import numpy as np
import pytest

from inference_ray.plugins.tracker.ball_tracker import DEFAULTS, BallTracker
from inference_ray.plugins.tracker.camera_motion import CameraMotion

from .ball_clips import (
    GAP, camera_motion, cone_and_ball_clip, frames_on, pan_steps, rolling_ball_clip, track_centres,
)


def track(detections, camera=None, **params):
    """Run the tracker with default parameters (overridden by ``params``) at 30 fps."""
    inputs = {"detections": detections}
    if camera is not None:
        inputs["camera_motion"] = camera
    return BallTracker(params).process(inputs)


# -- following the ball and filling gaps -------------------------------------------------------------------------

def test_a_short_gap_is_filled_and_marked_interpolated():
    """Frames where the detector missed the ball get a position from the path around them, marked as estimated."""
    detections, _ = rolling_ball_clip()
    states = track(detections)
    assert [states[i]["ball_status"] for i in GAP] == ["interpolated"] * len(GAP)


def test_the_path_lies_on_the_true_ball_within_a_pixel():
    """Detected and gap-filled positions match the truth; a filter that lags or overshoots would fail here."""
    detections, truth = rolling_ball_clip()
    assert np.abs(track_centres(track(detections)) - truth).max() < 1.0


def test_every_frame_with_a_ball_reports_a_position_uncertainty():
    """ball_sigma is the smoothed position std per frame; 0 would claim an exact position."""
    detections, _ = rolling_ball_clip()
    assert all(s["ball_sigma"] > 0 for s in track(detections))


def test_detections_of_any_class_are_used():
    """object_tracker passes only ball candidates; a class filter here would drop the ball of a detector whose
    ball class id differs (37 here)."""
    detections, _ = rolling_ball_clip(gap=())
    for frame in detections:
        frame[0]["cls_id"] = 37
    assert all(s["ball_status"] == "detected" for s in track(detections))


# -- camera motion -----------------------------------------------------------------------------------------------

def test_a_pan_that_starts_while_the_ball_is_unseen_is_compensated():
    """The camera starts panning 8 px/frame halfway through the gap, so in the image the ball's path bends where
    nobody saw it. The gap must follow the ball's real, straight motion as seen from the panning camera.
    Without compensation the fill is 8 px off; with the homographies applied the wrong way round, 16 px."""
    steps = pan_steps(120, 8.0, start=GAP.start + 3)
    detections, truth = rolling_ball_clip(steps=steps)
    states = track(detections, camera_motion(steps))
    assert [states[i]["ball_status"] for i in GAP] == ["interpolated"] * len(GAP)
    assert np.abs(track_centres(states) - truth).max() < 1.0


def test_identity_camera_motion_changes_nothing():
    """camera_motion mode "on" passes the motion of a fixed camera too (identity homographies); the path must be
    the same as without any camera motion."""
    detections, _ = rolling_ball_clip()
    without = track(detections)
    with_identity = track(detections, CameraMotion.identity(len(detections)))
    assert np.allclose(track_centres(without), track_centres(with_identity))


# -- parameters of older releases --------------------------------------------------------------------------------

def test_removed_parameters_are_ignored_with_a_warning(caplog):
    """Runs recorded before online linking, the static-object filter and the pwca motion model were removed still
    carry those keys. Re-running them must not fail: the keys are named in a warning and have no effect."""
    detections, _ = rolling_ball_clip()
    with caplog.at_level(logging.WARNING):
        old = track(detections, linking="online", static_filter=True, motion_model="pwca")
    assert "unknown tracker_params key(s) ignored: linking, motion_model, static_filter" in caplog.text
    assert np.allclose(track_centres(old), track_centres(track(detections)), equal_nan=True)


# -- decoys: a spot the detector calls "ball" that never moves ---------------------------------------------------

def test_without_the_decoy_rule_the_path_sits_on_the_cone():
    """Why the decoy rule exists: the path search rewards every detection, so a cone detected in every frame
    outscores the real ball, which is seen only in runs."""
    detections, _, cone = cone_and_ball_clip()
    assert frames_on(track(detections, decoy_tracklets=False), cone) > len(detections) // 2


def test_the_decoy_rule_keeps_the_path_off_the_cone():
    """A spot that stands still for longer than decoy_min_span (60 s) is left out of the path."""
    detections, _, cone = cone_and_ball_clip()
    assert frames_on(track(detections), cone) == 0


def test_the_decoy_rule_keeps_the_real_ball():
    """Leaving the cone out must not cost the ball: wherever the ball was detected, the path is on it."""
    detections, ball, _ = cone_and_ball_clip()
    states = track(detections)
    detected = np.array([s["ball_status"] == "detected" for s in states])
    assert np.abs(track_centres(states)[detected] - ball[detected]).max() < 1.0


def test_with_a_panning_camera_the_drifting_cone_needs_the_camera_motion():
    """While the camera pans, the cone drifts across the image (480 px over the clip): without the camera's motion
    it does not look still and the path sits on it again."""
    detections, _, cone = cone_and_ball_clip(px_per_frame=0.2)
    assert frames_on(track(detections), cone) > len(detections) // 2


def test_with_a_panning_camera_the_cone_is_still_found():
    """Given the camera's motion, the decoy rule compares positions in frame 0's plane, where the cone is still."""
    detections, _, cone = cone_and_ball_clip(px_per_frame=0.2)
    camera = camera_motion(pan_steps(len(detections), 0.2))
    assert frames_on(track(detections, camera), cone) == 0


def test_clips_shorter_than_decoy_min_span_are_never_filtered():
    """In a short clip a still spot may be the ball at rest (a set piece), so no decoy is looked for. Checked on
    the tracklets themselves: the decoy step must hand them on unchanged."""
    detections, _, _ = cone_and_ball_clip(n=DEFAULTS["decoy_min_span"] - 1)
    tracker = BallTracker({})
    candidates = [np.asarray(c) for c in tracker.preprocess({"detections": detections})]
    tracklets = tracker._build_tracklets(candidates, None)
    assert tracker._drop_decoys(tracklets) == (tracklets, "")


def test_decoy_min_span_is_a_duration_and_scales_with_the_frame_rate():
    """decoy_min_span is given in frames at 30 fps; at 15 fps the same 60 s are half as many frames."""
    assert BallTracker({}, fps=15).decoy_min_span == DEFAULTS["decoy_min_span"] // 2


# -- frame-rate gate ---------------------------------------------------------------------------------------------

@pytest.mark.parametrize("params, fps, usable", [
    pytest.param({}, 10, True, id="default_min_fps_reached"),
    pytest.param({}, 5, False, id="below_default_min_fps"),
    pytest.param({"min_fps": 5}, 5, True, id="min_fps_lowered_by_request"),
])
def test_the_tracker_is_usable_only_from_min_fps(params, fps, usable):
    """Below min_fps (10) the ball moves too far between frames to link it; object_tracker then writes the
    candidates untracked instead."""
    assert BallTracker(params, fps=fps).usable is usable
