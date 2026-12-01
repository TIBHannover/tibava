"""Camera motion estimate (inference_ray/plugins/tracker/camera_motion.py), which the ball tracker uses to
compensate pans and zooms.

The frames are synthetic: a 640x360 window sliding over a larger random texture, so the true step between two
frames is known exactly. A view panning right by p px/frame has a true step (CameraMotion.rel, frame t -> t-1) of
a translation by +p. Needs OpenCV; skipped without it.
"""
import numpy as np
import pytest

from inference_ray.plugins.tracker.ball_tracker import BallTracker
from inference_ray.plugins.tracker.camera_motion import CameraMotionEstimator, apply_h

from .ball_clips import camera_motion, pan_steps, rolling_ball_clip, track_centres

cv2 = pytest.importorskip("cv2")
W, H = 640, 360
CORNERS = np.array([[0, 0], [W, 0], [W, H], [0, H]], dtype=np.float64)


def texture(seed=0, h=H + 200, w=W + 400):
    """A random texture (RGB uint8) with enough corners for the feature trackers."""
    rng = np.random.default_rng(seed)
    grey = cv2.GaussianBlur(rng.uniform(0, 255, (h, w)).astype(np.float32), (0, 0), 2.0)
    grey = cv2.normalize(grey, None, 0, 255, cv2.NORM_MINMAX).astype(np.uint8)
    return np.repeat(grey[:, :, None], 3, axis=2)


def panning_view(n, pan_x, pan_y=0.0, seed=0):
    """``n`` frames of a camera panning by (pan_x, pan_y) px per frame (right / down) over the texture."""
    background = texture(seed, H + 100 + int(abs(pan_y) * n), W + 100 + int(abs(pan_x) * n))  # never runs out
    frames = []
    for t in range(n):
        shift = np.float32([[1, 0, -(50 + pan_x * t)], [0, 1, -(50 + pan_y * t)]])
        frames.append(cv2.warpAffine(background, shift, (W, H), flags=cv2.INTER_LINEAR))
    return frames


def estimate(frames, boxes=None, **params):
    estimator = CameraMotionEstimator(params, fps=30)
    for i, frame in enumerate(frames):
        estimator.add(frame, None if boxes is None else boxes[i])
    return estimator, estimator.finalize()


# -- a pan is recovered ------------------------------------------------------------------------------------------

@pytest.fixture(scope="module", params=["klt", "orb"])
def pan_estimate(request):
    """Both feature types on 12 frames of a camera panning 3 px/frame right and 1.5 px/frame down."""
    return estimate(panning_view(12, 3.0, 1.5), features=request.param)


def test_a_panning_camera_is_reported_as_moving(pan_estimate):
    """In the default auto mode only a moving camera's motion is passed on to the tracker."""
    estimator, motion = pan_estimate
    assert estimator.moving and motion is not None


def test_every_step_of_a_clean_pan_is_estimated(pan_estimate):
    """No step falls back to a guess (ok False) on a textured, unobstructed view."""
    _, motion = pan_estimate
    assert motion.ok.all()


def test_every_step_matches_the_true_pan(pan_estimate):
    """Each step moves the image corners by the true pan (+3, +1.5) to within half a pixel."""
    _, motion = pan_estimate
    for t in range(1, len(motion)):
        assert np.abs(apply_h(motion.rel[t], CORNERS) - (CORNERS + [3.0, 1.5])).max() < 0.5


# -- modes -------------------------------------------------------------------------------------------------------

def test_auto_mode_passes_no_motion_for_a_fixed_camera():
    """A fixed camera then tracks exactly as without any estimate."""
    estimator, motion = estimate(panning_view(10, 0.0))
    assert motion is None and estimator.moving is False


def test_on_mode_passes_the_motion_even_for_a_fixed_camera():
    _, motion = estimate(panning_view(10, 0.0), mode="on")
    assert motion is not None


def test_off_mode_estimates_nothing():
    _, motion = estimate(panning_view(2, 3.0), mode="off")
    assert motion is None


# -- what moves on its own is masked out -------------------------------------------------------------------------

def with_followed_player(frames):
    """Paste a large textured object (half the frame: a player close to the camera) that the camera follows, so
    it stays at the same image spot while the background pans; returns the frames and its box per frame, as the
    detector would report it."""
    player = texture(seed=1, h=300, w=320)
    box = np.array([[160, 10, 480, 310]], dtype=np.float64)
    for frame in frames:
        frame[10:310, 160:480] = player
    return frames, [box] * len(frames)


def test_detection_boxes_are_masked_out_of_the_estimate():
    """With the player's box masked, the estimate follows the background's 4 px/frame pan."""
    frames, boxes = with_followed_player(panning_view(8, 4.0))
    _, motion = estimate(frames, boxes, mode="on")
    assert np.abs(motion.rel[1:, 0, 2] - 4.0).max() < 0.3


def test_an_unmasked_followed_player_drags_the_estimate():
    """Why the boxes are masked: unmasked, the player's corners vote for "no motion" and pull steps off the pan."""
    frames, _ = with_followed_player(panning_view(8, 4.0))
    _, motion = estimate(frames, None, mode="on")
    assert np.abs(motion.rel[1:, 0, 2] - 4.0).max() > 2.0


# -- the estimate drives the ball tracker ------------------------------------------------------------------------

PAN = 6.0


@pytest.fixture(scope="module")
def ball_with_estimated_pan():
    """A ball rolling under a camera that pans 6 px/frame, and the motion estimated from that camera's frames."""
    detections, truth = rolling_ball_clip(steps=pan_steps(120, PAN))
    _, motion = estimate(panning_view(len(detections), PAN))
    return detections, truth, motion


def test_an_estimated_pan_is_close_to_the_true_one(ball_with_estimated_pan):
    """Every estimated step is within 0.05 of the true homography."""
    _, _, motion = ball_with_estimated_pan
    assert np.abs(motion.rel - camera_motion(pan_steps(len(motion), PAN)).rel).max() < 0.05


def test_the_ball_is_tracked_alike_with_the_estimated_and_the_true_motion(ball_with_estimated_pan):
    """The estimate is good enough that the tracker's output does not change: same statuses, positions within
    half a pixel, and still on the true ball."""
    detections, truth, estimated = ball_with_estimated_pan
    with_estimate = BallTracker({}).process({"detections": detections, "camera_motion": estimated})
    with_truth = BallTracker({}).process(
        {"detections": detections, "camera_motion": camera_motion(pan_steps(len(detections), PAN))})
    assert [s["ball_status"] for s in with_estimate] == [s["ball_status"] for s in with_truth]
    assert np.abs(track_centres(with_estimate) - track_centres(with_truth)).max() < 0.5
    assert np.abs(track_centres(with_estimate) - truth).max() < 1.0
