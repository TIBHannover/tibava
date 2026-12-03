"""Provenance (T15): a plugin run records the parameters it ran with and the version of every Ray plugin it called,
so a result can be traced to the exact settings and model code that produced it."""
import json
import types

import pytest

from backend.models import PluginRun
from backend.serializers.object_tracker import DETECTOR_DEFAULTS
from tests.factories import make_run, make_video


@pytest.fixture
def video(alice):
    return make_video(alice)


def test_run_records_the_parameters_the_server_filled_in(client, video, enqueued_tasks):
    """Not only what was requested: the preset's checkpoint chosen by the server is on the run, and the API shows
    the same parameters."""
    r = client.post("/plugin/run/new", json.dumps({"plugin": "object_tracker", "video_id": video.id.hex,
                                                   "parameters": {"detector": "yolo11"}}),
                    content_type="application/json")
    run = PluginRun.objects.get(id=r.json()["plugin_run_id"])
    assert run.parameters["detector"] == "yolo11"
    assert run.parameters["detector_params"]["checkpoint"] == DETECTOR_DEFAULTS["yolo11"]["checkpoint"]
    assert r.json()["entry"]["parameters"] == run.parameters


def analyser_client(run, results):
    """A stand-in for TaskAnalyserClient: every job id is "job", its results ``results``."""
    return types.SimpleNamespace(plugin_run_db=run, run_plugin=lambda *a, **k: "job",
                                 get_plugin_results=lambda **k: results)


def test_each_analyser_job_appends_the_ray_plugin_version(video, deployed_ray_plugins):
    """A task calling two Ray plugins records both, in call order, with the versions deployed at the time."""
    from backend.utils.task import Task

    run = make_run(video, type="calibration_lens_solve", status=PluginRun.STATUS_RUNNING)
    deployed_ray_plugins.update({"calibration_static_dlt": "0.1", "calibration_lens_solve": "0.3"})
    client = analyser_client(run, types.SimpleNamespace(outputs=[]))
    Task().run_analyser(client, "calibration_static_dlt")
    Task().run_analyser(client, "calibration_lens_solve")
    run.refresh_from_db()
    assert run.provenance == [{"ray_plugin": "calibration_static_dlt", "version": "0.1"},
                              {"ray_plugin": "calibration_lens_solve", "version": "0.3"}]


def test_the_model_files_a_job_used_are_recorded_by_content(video, deployed_ray_plugins):
    """A checkpoint replaced under the same name shows in the provenance; a file the analyser could not read is null."""
    from backend.utils.task import Task

    run = make_run(video, type="object_tracker", status=PluginRun.STATUS_RUNNING)
    deployed_ray_plugins.update({"object_tracker": "0.5"})
    result = types.SimpleNamespace(outputs=[], model_sha256={"/models/yolox/b.pth": "", "/models/yolox/a.pth": "ab12"})
    Task().run_analyser(analyser_client(run, result), "object_tracker")
    run.refresh_from_db()
    assert run.provenance == [{"ray_plugin": "object_tracker", "version": "0.5",
                               "models": {"/models/yolox/a.pth": "ab12", "/models/yolox/b.pth": None}}]


def test_failed_analyser_job_records_nothing(video):
    """Only jobs that delivered results produced something to trace."""
    from backend.utils.task import Task, TaskFailure

    run = make_run(video, type="calibration_static_dlt", status=PluginRun.STATUS_RUNNING)
    with pytest.raises(TaskFailure):
        Task().run_analyser(analyser_client(run, None), "calibration_static_dlt")
    run.refresh_from_db()
    assert run.provenance is None
