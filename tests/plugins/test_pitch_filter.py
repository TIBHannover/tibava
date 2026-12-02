"""pitch_filter: off-pitch tracks become bystanders or are removed.

Identity calibration: relative video coordinates = relative pitch coordinates (105 x 68 m).
Rows: [entity_id, team_id, game_section, x_center, y_bottom, x, y, w, h, score]; team 0 ball, 1 bystander,
2 referee, 3 a team.
"""
import json

import numpy as np
import pytest

from backend.models import Calibration, CalibrationAssets, PluginRun, PluginRunResult
from backend.serializers.pitch_filter import PitchFilterSerializer
from backend.tasks.pitch_filter import (
    apply_pitch_filter, compute_convex_hull, in_convex_hull, off_pitch_tracks, parse_clicks, play_area_hull,
    video_clicks_to_pitch,
)
import backend.tasks.pitch_filter as pitch_filter_module
from data import DataManager
from tests.factories import make_run, make_user, make_video, run_plugin_now

IDENTITY = [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]]
PITCH = (105.0, 68.0)
ON_PITCH, BEYOND_TOUCH_LINE, OFF_ONCE, BALL, REFEREE = 1, 2, 3, 0, 7
TEAM, BYSTANDER = 3, 1


def row(entity, team, foot_x, foot_y):
    return [entity, team, 0, foot_x, foot_y, foot_x - 0.01, foot_y - 0.05, 0.02, 0.05, 0.9]


def tracklets():
    """4 frames: a player on the pitch, one always off, one off once (throw-in), ball and referee off."""
    frames = {}
    for i in range(4):
        frames[str(i * 40)] = [
            row(ON_PITCH, TEAM, 0.5, 0.5),
            row(BEYOND_TOUCH_LINE, TEAM, 0.5, 1.2),
            row(OFF_ONCE, TEAM, 1.1 if i == 0 else 0.9, 0.5),
            row(BALL, 0, 1.5, 1.5),
            row(REFEREE, 2, -0.5, 0.5),
        ]
    return frames


def judge(frames, margin_m=3.0, min_outside_fraction=0.5):
    return off_pitch_tracks(frames, IDENTITY, None, *PITCH, margin_m=margin_m,
                            min_outside_fraction=min_outside_fraction)


# -- which tracks are off the pitch ------------------------------------------------------------------------------

def test_only_a_track_off_the_pitch_most_of_the_time_is_judged_off():
    """Off in 1 of 4 frames (throw-in) stays a player."""
    off, _ = judge(tracklets())
    assert off == {BEYOND_TOUCH_LINE}


def test_stats_count_frames_outside_per_track():
    """(outside, judged) per track."""
    _, stats = judge(tracklets())
    assert (stats[ON_PITCH], stats[BEYOND_TOUCH_LINE], stats[OFF_ONCE]) == ((0, 4), (4, 4), (1, 4))


def test_the_ball_and_referees_are_never_judged():
    _, stats = judge(tracklets())
    assert BALL not in stats and REFEREE not in stats


@pytest.mark.parametrize("margin_m, judged_off", [
    pytest.param(3.0, False, id="within_3m_margin"),
    pytest.param(1.0, True, id="beyond_1m_margin"),
])
def test_the_margin_widens_the_pitch(margin_m, judged_off):
    """2 m beyond the goal line."""
    player = 1
    frames = {"0": [row(player, TEAM, 1.0 + 2.0 / PITCH[0], 0.5)]}
    assert (player in judge(frames, margin_m=margin_m)[0]) is judged_off


# -- a play area clicked on the pitch model -----------------------------------------------------------------------

def rel(*points):
    """Clicks as the frontend sends them."""
    return [{"x": x, "y": y} for x, y in points]


RIGHT_HALF = rel((0.6, 0.0), (1.0, 0.0), (1.0, 1.0), (0.6, 1.0))   # x from 63 m


def test_the_play_area_hull_is_in_metres_and_ignores_click_order_and_inner_points():
    clicks = rel((1.0, 1.0), (0.8, 0.5), (0.6, 0.0), (0.6, 1.0), (1.0, 0.0))   # (0.8, 0.5) lies inside
    assert set(play_area_hull(parse_clicks(clicks), *PITCH)) == {(63.0, 0.0), (105.0, 0.0), (105.0, 68.0), (63.0, 68.0)}


def test_clicks_on_one_line_have_no_play_area():
    with pytest.raises(ValueError):
        play_area_hull(parse_clicks(rel((0.1, 0.1), (0.5, 0.5), (0.9, 0.9))), *PITCH)


def test_the_hull_test_on_the_whole_pitch_is_the_rectangle_test():
    hull = compute_convex_hull([(0.0, 0.0), (105.0, 0.0), (105.0, 68.0), (0.0, 68.0)])
    for x, y in [(52.5, 34.0), (107.0, 34.0), (109.0, 34.0), (50.0, -2.9), (50.0, 71.5), (-3.5, 10.0)]:
        rectangle = -3.0 <= x <= 108.0 and -3.0 <= y <= 71.0
        assert in_convex_hull(hull, x, y, margin=3.0) is rectangle, (x, y)


def test_a_track_outside_the_play_area_is_judged_off():
    off, _ = off_pitch_tracks(tracklets(), IDENTITY, None, *PITCH, margin_m=3.0, min_outside_fraction=0.5,
                              play_area=play_area_hull(parse_clicks(RIGHT_HALF), *PITCH))
    assert off == {ON_PITCH, BEYOND_TOUCH_LINE}


def test_the_margin_widens_the_play_area():
    """10.5 m outside: off with 3 m, on with 12 m."""
    area = play_area_hull(parse_clicks(RIGHT_HALF), *PITCH)
    frames = {"0": [row(ON_PITCH, TEAM, 0.5, 0.5)]}
    judge_area = lambda m: off_pitch_tracks(frames, IDENTITY, None, *PITCH, m, 0.5, area)[0]
    assert judge_area(3.0) == {ON_PITCH} and judge_area(12.0) == set()


# -- a play area clicked on the video ------------------------------------------------------------------------------

# horizon at video y = 0.2, far touch line at 0.4, near touch line at 1.0
PERSPECTIVE = [[1.0, 0.0, 0.0], [0.0, 4.0 / 3.0, -8.0 / 15.0], [0.0, 1.0, -0.2]]


def test_video_clicks_with_the_identity_calibration_are_pitch_clicks():
    clicks = parse_clicks(RIGHT_HALF)
    np.testing.assert_allclose(video_clicks_to_pitch(clicks, IDENTITY, None), clicks)


@pytest.mark.parametrize("sign", [1.0, -1.0], ids=["H", "minus_H"])
def test_video_clicks_go_through_the_homography(sign):
    """-H is the same calibration."""
    H = (sign * np.asarray(PERSPECTIVE)).tolist()
    pitch = video_clicks_to_pitch(parse_clicks(rel((0.4, 0.4), (0.4, 1.0))), H, None)
    np.testing.assert_allclose(pitch, [[0.4 / 0.2, 0.0], [0.4 / 0.8, 1.0]])


@pytest.mark.parametrize("click, reason", [
    pytest.param((0.5, 0.1), "horizon", id="above_the_horizon"),
    pytest.param((0.5, 0.21), "far off the pitch", id="just_below_the_horizon"),
    pytest.param((0.5, 1.2), "outside the video frame", id="outside_the_frame"),
])
def test_video_clicks_off_the_ground_are_rejected(click, reason):
    with pytest.raises(ValueError, match=reason):
        video_clicks_to_pitch(parse_clicks(rel((0.4, 0.5), (0.6, 0.5), click)), PERSPECTIVE, None)


def test_video_clicks_beyond_the_lens_model_are_rejected(monkeypatch):
    def undistort(points, lens):
        out = np.asarray(points, dtype=np.float64).copy()
        out[1] = np.nan
        return out
    monkeypatch.setattr(pitch_filter_module, "undistort_with_snapshot", undistort)
    with pytest.raises(ValueError, match="point 2 .*lens model"):
        video_clicks_to_pitch(parse_clicks(RIGHT_HALF), IDENTITY, {"model": "angular"})


# -- what happens to them ----------------------------------------------------------------------------------------

def test_bystander_action_relabels_the_track():
    relabelled = apply_pitch_filter(tracklets(), {BEYOND_TOUCH_LINE}, "bystander")
    assert all(r[1] == BYSTANDER for rows in relabelled.values() for r in rows if r[0] == BEYOND_TOUCH_LINE)


def test_bystander_action_leaves_the_other_tracks_alone():
    relabelled = apply_pitch_filter(tracklets(), {BEYOND_TOUCH_LINE}, "bystander")
    assert all(r[1] == TEAM for rows in relabelled.values() for r in rows if r[0] in (ON_PITCH, OFF_ONCE))


def test_remove_action_drops_exactly_that_tracks_rows():
    frames = tracklets()
    removed = apply_pitch_filter(frames, {BEYOND_TOUCH_LINE}, "remove")
    assert all(r[0] != BEYOND_TOUCH_LINE for rows in removed.values() for r in rows)
    assert sum(map(len, removed.values())) == sum(map(len, frames.values())) - 4


# -- parameters --------------------------------------------------------------------------------------------------

def test_parameter_defaults():
    s = PitchFilterSerializer(data={"object_tracker_id": "0" * 32, "calibration_id": "1" * 32})
    assert s.is_valid(), s.errors
    assert (s.validated_data["margin_m"], s.validated_data["min_outside_fraction"]) == (3.0, 0.5)
    assert s.validated_data["action"] == "bystander"


@pytest.mark.parametrize("pitch_limiter", [
    pytest.param(rel((0.1, 0.1), (0.9, 0.1)), id="fewer_than_3_points"),
    pytest.param([{"x": 0.1}, {"x": 0.9, "y": 0.1}, {"x": 0.5, "y": 0.9}], id="point_without_y"),
])
def test_an_invalid_play_area_is_rejected(pitch_limiter):
    data = {"object_tracker_id": "0" * 32, "calibration_id": "1" * 32, "pitch_limiter": pitch_limiter}
    assert not PitchFilterSerializer(data=data).is_valid()


def test_the_play_area_space_defaults_to_the_pitch_model():
    data = {"object_tracker_id": "0" * 32, "calibration_id": "1" * 32, "pitch_limiter": RIGHT_HALF}
    s = PitchFilterSerializer(data=data)
    assert s.is_valid(), s.errors
    assert s.validated_data["pitch_limiter_space"] == "pitch"


def test_a_calibration_is_required():
    assert not PitchFilterSerializer(data={"object_tracker_id": "0" * 32}).is_valid()


# -- the backend task --------------------------------------------------------------------------------------------

@pytest.fixture
def video(db):
    return make_video(make_user("owner"), name="v", field_length=PITCH[0], field_width=PITCH[1])


def tracker_run(video):
    """A finished object_tracker run with ``tracklets()``."""
    run = make_run(video, type="object_tracker", status=PluginRun.STATUS_DONE)
    with DataManager("/predictions/").create_data("BboxesData") as data:
        data.bboxes = json.dumps(tracklets())
        data.meta_data = json.dumps({"video": {"fps": 25.0, "h": 1080, "w": 1920}})
    PluginRunResult.objects.create(plugin_run=run, data_id=data.id, name="bboxes", type=PluginRunResult.TYPE_BBOXES)
    return run


def calibration(video, computed=True):
    asset = CalibrationAssets.objects.create(owner=video.owner, video=video, name="cal", sport="soccer")
    if computed:
        asset.apply_calibration(Calibration.objects.create(calibration_asset=asset, homography_matrix=IDENTITY))
    return asset


def test_task_writes_the_filtered_tracklets_as_a_new_result(video):
    tracker = tracker_run(video)
    run = run_plugin_now(video, "pitch_filter",
                         {"object_tracker_id": tracker.id.hex, "calibration_id": calibration(video).id.hex})

    assert run.status == PluginRun.STATUS_DONE, run.failure_reason
    assert run.source_plugin_run_id == tracker.id
    result = PluginRunResult.objects.get(plugin_run=run, type=PluginRunResult.TYPE_BBOXES)
    with DataManager("/predictions/").load(result.data_id) as data:
        bboxes, meta = json.loads(data.bboxes), json.loads(data.meta_data)
    teams = {r[0]: r[1] for rows in bboxes.values() for r in rows}
    assert teams == {ON_PITCH: TEAM, BEYOND_TOUCH_LINE: BYSTANDER, OFF_ONCE: TEAM, BALL: 0, REFEREE: 2}
    assert meta["video"] == {"fps": 25.0, "h": 1080, "w": 1920}
    assert meta["player_ids"]["2"]["team_id"] == BYSTANDER and meta["player_ids"]["1"]["team_id"] == TEAM


def test_task_fails_with_a_reason_for_a_calibration_that_was_never_computed(video):
    tracker = tracker_run(video)
    run = run_plugin_now(video, "pitch_filter", {"object_tracker_id": tracker.id.hex,
                                                 "calibration_id": calibration(video, computed=False).id.hex})
    assert run.status == PluginRun.STATUS_ERROR
    assert run.failure_reason["type"] == "calibration_not_computed"


def test_task_filters_by_the_play_area(video):
    tracker = tracker_run(video)
    run = run_plugin_now(video, "pitch_filter", {"object_tracker_id": tracker.id.hex,
                                                 "calibration_id": calibration(video).id.hex,
                                                 "pitch_limiter": RIGHT_HALF})
    assert run.status == PluginRun.STATUS_DONE, run.failure_reason
    result = PluginRunResult.objects.get(plugin_run=run, type=PluginRunResult.TYPE_BBOXES)
    with DataManager("/predictions/").load(result.data_id) as data:
        teams = {r[0]: r[1] for rows in json.loads(data.bboxes).values() for r in rows}
    assert (teams[ON_PITCH], teams[BEYOND_TOUCH_LINE], teams[OFF_ONCE]) == (BYSTANDER, BYSTANDER, TEAM)


def test_task_filters_by_a_play_area_clicked_on_the_video(video):
    """Identity calibration: same result as the pitch clicks."""
    tracker = tracker_run(video)
    run = run_plugin_now(video, "pitch_filter", {"object_tracker_id": tracker.id.hex,
                                                 "calibration_id": calibration(video).id.hex,
                                                 "pitch_limiter": RIGHT_HALF, "pitch_limiter_space": "video"})
    assert run.status == PluginRun.STATUS_DONE, run.failure_reason
    result = PluginRunResult.objects.get(plugin_run=run, type=PluginRunResult.TYPE_BBOXES)
    with DataManager("/predictions/").load(result.data_id) as data:
        teams = {r[0]: r[1] for rows in json.loads(data.bboxes).values() for r in rows}
    assert (teams[ON_PITCH], teams[BEYOND_TOUCH_LINE], teams[OFF_ONCE]) == (BYSTANDER, BYSTANDER, TEAM)


def test_task_fails_with_a_reason_for_a_video_click_off_the_ground(video):
    tracker = tracker_run(video)
    run = run_plugin_now(video, "pitch_filter", {"object_tracker_id": tracker.id.hex,
                                                 "calibration_id": calibration(video).id.hex,
                                                 "pitch_limiter": rel((0.1, 0.1), (0.9, 0.1), (0.5, 1.5)),
                                                 "pitch_limiter_space": "video"})
    assert run.status == PluginRun.STATUS_ERROR
    assert run.failure_reason["type"] == "pitch_limiter_not_on_pitch"


def test_task_fails_with_a_reason_for_a_play_area_on_one_line(video):
    tracker = tracker_run(video)
    run = run_plugin_now(video, "pitch_filter", {"object_tracker_id": tracker.id.hex,
                                                 "calibration_id": calibration(video).id.hex,
                                                 "pitch_limiter": rel((0.1, 0.1), (0.5, 0.5), (0.9, 0.9))})
    assert run.status == PluginRun.STATUS_ERROR
    assert run.failure_reason["type"] == "invalid_pitch_limiter"
