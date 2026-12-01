"""A failed plugin run carries why it failed (PluginRun.failure_reason: type, message, details), for the frontend
to show instead of a bare "error"."""
import pytest

from backend.models import CalibrationAssets, PluginRun, Video
from backend.utils.task import TaskFailure
from tests.factories import make_run, make_user, make_video, run_plugin_now


@pytest.fixture
def video(db):
    return make_video(make_user("owner"))


@pytest.fixture
def grpc_settings(settings):
    # read by the calibration tasks' __init__; the tests fail before any analyser call
    settings.GRPC_HOST, settings.GRPC_PORT = "localhost", 1


# -- how a reason is recorded ------------------------------------------------------------------------------------

def test_task_failure_is_stored_and_published(video, register_plugin, published_events):
    """A task raises TaskFailure with a type and details; the run keeps them and the browser is told live."""
    def call(self, **kwargs):
        raise TaskFailure("not_enough_keypoints", "needs 6, got 2", count=2, required=6)

    register_plugin("failing", call)
    run = run_plugin_now(video, "failing")
    assert run.status == PluginRun.STATUS_ERROR
    assert run.failure_reason == {
        "type": "not_enough_keypoints", "message": "needs 6, got 2", "details": {"count": 2, "required": 6}
    }
    assert any(
        p["type"] == "plugin_run.update" and p["entry"]["failure_reason"] == run.failure_reason
        for _, p in published_events
    )


def test_unexpected_error_text_is_not_exposed(video, register_plugin):
    """An exception's text may hold paths or internals; the user only learns that it was an internal error."""
    def call(self, **kwargs):
        raise RuntimeError("/mnt/data/secret/path exploded")

    register_plugin("crashing", call)
    run = run_plugin_now(video, "crashing")
    assert run.status == PluginRun.STATUS_ERROR
    assert run.failure_reason == {"type": "internal_error"}


def test_reason_recorded_earlier_in_the_run_is_kept(video, register_plugin):
    """The first reason is the cause: the analyser timeout set during the run is not overwritten by the task's
    own TaskFailure that followed from it."""
    def call(self, plugin_run=None, **kwargs):
        # as the analyser timeout in analyser_client.py does, then the task gives up
        plugin_run.failure_reason = {"type": "analyser_timeout", "message": "...", "details": {}}
        raise TaskFailure("lens_solver_failed", "The lens solver could not fit a lens to this video")

    register_plugin("timing_out", call)
    assert run_plugin_now(video, "timing_out").failure_reason["type"] == "analyser_timeout"


def test_successful_run_has_no_reason(video, register_plugin):
    register_plugin("fine", lambda self, **kwargs: {})
    run = run_plugin_now(video, "fine")
    assert run.status == PluginRun.STATUS_DONE
    assert run.failure_reason is None
    assert run.to_dict()["failure_reason"] is None


# -- reasons of the run machinery --------------------------------------------------------------------------------

def test_unknown_plugin(video):
    """A run of a plugin this release no longer has (e.g. re-queued from an old release)."""
    run = run_plugin_now(video, "no_such_plugin")
    assert run.status == PluginRun.STATUS_ERROR
    assert run.failure_reason["type"] == "unknown_plugin"


def test_failed_dependency_names_the_run_it_depends_on(video):
    """team_clustering on a failed tracker run fails at once, pointing at the tracker run."""
    tracker = make_run(video, type="object_tracker", status=PluginRun.STATUS_ERROR)
    run = run_plugin_now(video, "team_clustering", {"object_tracker_id": tracker.id.hex})
    assert run.failure_reason["type"] == "dependency_failed"
    assert run.failure_reason["details"] == {"plugin_run_id": tracker.id.hex, "plugin": "object_tracker"}


def test_analyser_timeout_records_its_reason(video, settings, monkeypatch):
    """A job still RUNNING after PLUGIN_RUN_TIMEOUT is given up with the reason analyser_timeout, on the run
    object the task holds and in the database (test_timeouts.py covers the abort itself)."""
    import types
    from contextlib import nullcontext

    from backend.utils import analyser_client
    from interface import analyser_pb2

    run = make_run(video, type="calibration_lens_solve", status=PluginRun.STATUS_RUNNING)
    monkeypatch.setattr(analyser_client, "cancellation_watcher", lambda *a, **k: nullcontext(None))
    settings.PLUGIN_RUN_TIMEOUT = 0.2
    client = analyser_client.TaskAnalyserClient(host="localhost", port=1, plugin_run_db=run)
    running = types.SimpleNamespace(status=analyser_pb2.GetPluginStatusResponse.RUNNING, progress=0.1)
    monkeypatch.setattr(client, "get_plugin_status", lambda job_id: running)
    monkeypatch.setattr(client, "abort_plugin", lambda job_id: None)

    assert client.get_plugin_results("job-1") is None
    assert run.failure_reason["type"] == "analyser_timeout"
    run.refresh_from_db()
    assert run.failure_reason["type"] == "analyser_timeout"


# -- reasons of the calibration tasks ----------------------------------------------------------------------------

def test_calibration_with_too_few_points(video, grpc_settings):
    """A homography needs 4 point pairs; the details tell the user how many are missing."""
    asset = CalibrationAssets.objects.create(owner=video.owner, video=video, name="cal", sport="soccer")
    run = run_plugin_now(video, "calibration_static_dlt", {"calibration_id": asset.id.hex})
    assert run.failure_reason["type"] == "not_enough_point_correspondences"
    assert run.failure_reason["details"] == {"count": 0, "required": 4}


def keypoints(count):
    """``count`` distinct clicked pitch keypoints."""
    return [{"name": f"keypoint_{i}"} for i in range(count)]


def solve_lens(video, motion, keypoints, sport="soccer"):
    from backend.tasks.calibration_lens_solve import CalibrationLensSolve

    video.camera_motion = motion
    return CalibrationLensSolve().solve_lens(None, video, keypoints, 105.0, 68.0, sport, None)


@pytest.mark.parametrize("motion", [Video.CAMERA_MOTION_PAN, Video.CAMERA_MOTION_ZOOM, Video.CAMERA_MOTION_PAN_ZOOM])
def test_lens_solver_rejects_a_moving_camera(video, motion, grpc_settings):
    """The solver fits one lens to pitch markings across frames, which only works if the camera stands still."""
    with pytest.raises(TaskFailure) as failure:
        solve_lens(video, motion, keypoints(6))
    assert failure.value.type == "camera_not_static"
    assert failure.value.details == {"camera_motion": motion}


@pytest.mark.parametrize("motion", [Video.CAMERA_MOTION_UNKNOWN, None])
def test_lens_solver_needs_a_classified_camera(video, motion, grpc_settings):
    """Until camera_motion_classification has run, the solver doesn't guess that the camera is static."""
    with pytest.raises(TaskFailure) as failure:
        solve_lens(video, motion, keypoints(6))
    assert failure.value.type == "camera_motion_unknown"


def test_lens_solver_needs_six_keypoints(video, grpc_settings):
    """The details tell the user how many distinct keypoints are missing."""
    with pytest.raises(TaskFailure) as failure:
        solve_lens(video, Video.CAMERA_MOTION_STATIC, keypoints(5))
    assert failure.value.type == "not_enough_keypoints"
    assert failure.value.details == {"count": 5, "required": 6}


@pytest.mark.parametrize("motion, sport, clicks, notice", [
    pytest.param(Video.CAMERA_MOTION_PAN, "soccer", keypoints(6), "camera_not_static", id="moving_camera"),
    pytest.param(Video.CAMERA_MOTION_STATIC, "handball", keypoints(6), "unsupported_sport", id="no_pitch_model"),
    pytest.param(Video.CAMERA_MOTION_STATIC, "soccer", keypoints(5), "not_enough_keypoints", id="too_few_keypoints"),
    pytest.param(Video.CAMERA_MOTION_STATIC, "soccer", keypoints(5) + keypoints(5), "not_enough_keypoints",
                 id="repeated_clicks_count_once"),
])
def test_lens_solver_falls_back_instead_of_failing(video, motion, sport, clicks, notice, grpc_settings):
    """What the solver needs and doesn't get doesn't fail the run: lens_intrinsics returns no lens, so the
    homography is fitted without undistortion, and the reason is kept as the calibration's lens_notice
    (test_lens_solve_fallback.py runs the whole task)."""
    from backend.tasks.calibration_lens_solve import CalibrationLensSolve

    video.camera_motion = motion
    task = CalibrationLensSolve()
    assert task.lens_intrinsics(None, video, clicks, 105.0, 68.0, sport, None) is None
    assert task.lens_notice["type"] == notice
