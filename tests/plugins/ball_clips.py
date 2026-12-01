"""Synthetic ball clips for the ball tracker tests: detections whose true positions are known exactly.

Positions are image pixels. A camera that pans right by p px per frame slides the picture left by p px, so the
ball's image position is its position on the pitch minus how far the camera has panned so far.
"""
import numpy as np

from inference_ray.plugins.tracker.camera_motion import CameraMotion

GAP = range(50, 56)        # frames of rolling_ball_clip in which the detector misses the ball


def ball_detection(xy, conf=0.8, radius=6.0):
    """One ball candidate as the detector reports it: a box around ``xy`` and a confidence."""
    x, y = xy
    return {"xyxy": [x - radius, y - radius, x + radius, y + radius], "conf": conf}


def track_centres(states):
    """(N, 2) centre of the tracked ball per frame, NaN where the tracker reports no ball."""
    return np.array([s["ball_box"][:2] + s["ball_box"][2:] / 2 if s["ball_box"] is not None else [np.nan] * 2
                     for s in states])


def pan_steps(n, px_per_frame, start=1):
    """How far the camera pans in each frame: ``px_per_frame`` from frame ``start`` on, nothing before.

    Frame 0 never pans (it has no previous frame), so ``start`` below 1 counts as 1."""
    return np.where(np.arange(n) >= max(start, 1), float(px_per_frame), 0.0)


def camera_motion(steps):
    """The CameraMotion of a camera panning right by ``steps[t]`` px into frame t.

    CameraMotion.rel[t] maps frame t pixels to frame t-1 pixels. The picture slid left by steps[t], so a point at
    x in frame t was at x + steps[t] in frame t-1: a translation by +steps[t].
    """
    rel = np.tile(np.eye(3), (len(steps), 1, 1))
    rel[:, 0, 2] = steps
    return CameraMotion(rel)


def rolling_ball_clip(n=120, gap=GAP, steps=None):
    """A ball rolling right at 5 px/frame along y = 500, missed by the detector in ``gap``.

    ``steps``: the camera's pan per frame (``pan_steps``), none by default.
    Returns (detections per frame, true image position per frame).
    """
    on_pitch = np.c_[200 + 5.0 * np.arange(n), np.full(n, 500.0)]
    panned = np.zeros(n) if steps is None else np.cumsum(steps)
    image = on_pitch - np.c_[panned, np.zeros(n)]
    detections = [[] if i in gap else [ball_detection(image[i])] for i in range(n)]
    return detections, image


CONE = (900.0, 300.0)


def cone_and_ball_clip(n=2400, px_per_frame=0.0):
    """80 s at 30 fps: a cone the detector calls "ball" in every frame (conf 0.8), and the real ball, weaker
    (conf 0.6), moving on a loop and seen in runs of 30 frames with 10-frame gaps.

    ``px_per_frame``: the camera pans steadily, so the cone drifts left in the image.
    Returns (detections, true ball position, cone position), positions in image pixels per frame.
    """
    t = np.arange(n)
    ball = np.c_[300 + 200 * np.sin(t / 60.0), 600 + 100 * np.cos(t / 45.0)]
    panned = np.c_[px_per_frame * t, np.zeros(n)]
    ball, cone = ball - panned, np.asarray(CONE) - panned
    detections = [([ball_detection(ball[i], 0.6)] if i % 40 < 30 else []) + [ball_detection(cone[i], 0.8)]
                  for i in range(n)]
    return detections, ball, cone


def frames_on(states, xy, within_px=3.0):
    """How many frames the tracked ball sits on ``xy`` (one position, or one per frame)."""
    return int((np.linalg.norm(track_centres(states) - xy, axis=1) < within_px).sum())
