"""pitch_filter: tracks whose foot points stay off the pitch (spectators, coaches, ball boys) become bystanders, or
are removed.

The calibration is the identity homography, so a foot point's relative video coordinates are its relative pitch
coordinates: (0..1, 0..1) is on the 105 x 68 m pitch, x = 1.1 is 10.5 m beyond the goal line.
Rows follow the tracklet format: [entity_id, team_id, game_section, x_center, y_bottom, x, y, w, h, score], with
team 0 = ball, 1 = bystander, 2 = referee, 3 = a team.
"""
import json

import numpy as np

import pytest

from backend.models import Calibration, CalibrationAssets, PluginRun, PluginRunResult
from backend.serializers.pitch_filter import PitchFilterSerializer
from backend.tasks.pitch_filter import apply_pitch_filter, off_pitch_tracks
from data import DataManager
from tests.factories import make_run, make_user, make_video, run_plugin_now

IDENTITY = [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]]
PITCH = (105.0, 68.0)
ON_PITCH, BEYOND_TOUCH_LINE, OFF_ONCE, BALL, REFEREE = 1, 2, 3, 0, 7
TEAM, BYSTANDER = 3, 1


def row(entity, team, foot_x, foot_y):
    return [entity, team, 0, foot_x, foot_y, foot_x - 0.01, foot_y - 0.05, 0.02, 0.05, 0.9]


def tracklets():
    """4 frames: a player on the pitch; one 13.6 m beyond the touch line throughout; one off in 1 of 4 frames
    (a throw-in); the ball and a referee off the pitch, which are never judged."""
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
    """The throw-in taker (off in 25 % of the frames, below min_outside_fraction 0.5) stays a player."""
    off, _ = judge(tracklets())
    assert off == {BEYOND_TOUCH_LINE}


def test_stats_count_frames_outside_per_track():
    """(frames outside, frames judged) per track, for the run's log."""
    _, stats = judge(tracklets())
    assert (stats[ON_PITCH], stats[BEYOND_TOUCH_LINE], stats[OFF_ONCE]) == ((0, 4), (4, 4), (1, 4))


def test_the_ball_and_referees_are_never_judged():
    """The ball leaves the pitch in play and referees' assistants work along the lines."""
    _, stats = judge(tracklets())
    assert BALL not in stats and REFEREE not in stats


@pytest.mark.parametrize("margin_m, judged_off", [
    pytest.param(3.0, False, id="within_3m_margin"),
    pytest.param(1.0, True, id="beyond_1m_margin"),
])
def test_the_margin_widens_the_pitch(margin_m, judged_off):
    """A player 2 m beyond the goal line (e.g. fetching the ball) is still on the pitch with the 3 m default."""
    player = 1
    frames = {"0": [row(player, TEAM, 1.0 + 2.0 / PITCH[0], 0.5)]}
    assert (player in judge(frames, margin_m=margin_m)[0]) is judged_off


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


def test_a_calibration_is_required():
    """Without a homography there is no pitch to compare the foot points with."""
    assert not PitchFilterSerializer(data={"object_tracker_id": "0" * 32}).is_valid()


# -- the backend task --------------------------------------------------------------------------------------------

@pytest.fixture
def video(db):
    return make_video(make_user("owner"), name="v", field_length=PITCH[0], field_width=PITCH[1])


def tracker_run(video, track_embeddings=None):
    """A finished object_tracker run whose result holds ``tracklets()``."""
    run = make_run(video, type="object_tracker", status=PluginRun.STATUS_DONE)
    with DataManager("/predictions/").create_data("BboxesData") as data:
        data.bboxes = json.dumps(tracklets())
        data.meta_data = json.dumps({"video": {"fps": 25.0, "h": 1080, "w": 1920}})
        data.track_embeddings = track_embeddings
    PluginRunResult.objects.create(plugin_run=run, data_id=data.id, name="bboxes", type=PluginRunResult.TYPE_BBOXES)
    return run


def calibration(video, computed=True):
    asset = CalibrationAssets.objects.create(owner=video.owner, video=video, name="cal", sport="soccer")
    if computed:
        asset.apply_calibration(Calibration.objects.create(calibration_asset=asset, homography_matrix=IDENTITY))
    return asset


def test_task_writes_the_filtered_tracklets_as_a_new_result(video):
    """End to end: the run reads the tracker's result, writes a new one with the off-pitch track relabelled, and
    keeps the video meta data and per-player teams consistent with it."""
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
    """The user picked a calibration whose homography doesn't exist yet; the UI shows the reason."""
    tracker = tracker_run(video)
    run = run_plugin_now(video, "pitch_filter", {"object_tracker_id": tracker.id.hex,
                                                 "calibration_id": calibration(video, computed=False).id.hex})
    assert run.status == PluginRun.STATUS_ERROR
    assert run.failure_reason["type"] == "calibration_not_computed"


def test_task_keeps_the_trackers_exported_embeddings(video):
    """The track ids stay, so team_clustering can still use the embeddings on the filtered result."""
    emb = {"model_name": "osnet_ain_x1_0", "ids": [ON_PITCH, BEYOND_TOUCH_LINE], "features": np.eye(2, 8),
           "counts": [5, 5]}
    tracker = tracker_run(video, emb)
    run = run_plugin_now(video, "pitch_filter",
                         {"object_tracker_id": tracker.id.hex, "calibration_id": calibration(video).id.hex})
    result = PluginRunResult.objects.get(plugin_run=run, type=PluginRunResult.TYPE_BBOXES)
    with DataManager("/predictions/").load(result.data_id) as data:
        kept = data.load_track_embeddings()
    assert kept["ids"].tolist() == emb["ids"] and np.array_equal(kept["features"], np.eye(2, 8))
