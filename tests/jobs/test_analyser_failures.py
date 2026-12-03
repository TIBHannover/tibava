"""A failed analyser job says why, from Ray Serve through the analyser to the run's failure_reason.

Before, a plugin exception in Ray became a plain-text HTTP 500, the analyser turned that and
most other failures into "no outputs", and the backend recorded only internal_error (or a
KeyError in the task). The cause now travels as GetPluginStatusResponse.error_type; its text
stays in the logs.
"""
import asyncio
import json
import logging
import threading
import types
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import nullcontext

import pytest
import requests

from analyser import server
from analyser.server import AnalyserCacheWrapper, Commune
from backend.models import PluginRun
from backend.utils.task import Task, TaskFailure
from inference_ray import plugin as ray_plugin
from inference_ray.plugin import PluginJobError, read_plugin_response
from interface import analyser_pb2
from tests.factories import make_run, make_user, make_video

Status = analyser_pb2.GetPluginStatusResponse


# -- Ray Serve deployment ------------------------------------------------------------------------------------------

class Request:
    def __init__(self, body):
        self.body = body

    async def json(self):
        return self.body


def call_deployment(plugin, data_manager, body):
    from inference_ray.main import Deployment

    deployment = Deployment.func_or_class(plugin, data_manager)
    return asyncio.run(deployment(Request(body)))


def test_a_plugin_exception_is_answered_with_its_type_and_text():
    def crash(inputs, **kwargs):
        raise ValueError("bad frame")

    response = call_deployment(crash, types.SimpleNamespace(load=lambda id: object()),
                               {"inputs": {"video": "v1"}, "parameters": {}, "job_id": "job"})

    assert response.status_code == 500
    assert json.loads(response.body) == {"error": {"type": "plugin_failed", "message": "ValueError: bad frame"}}


def test_a_missing_input_is_reported_before_the_plugin_runs():
    called = []
    response = call_deployment(lambda *a, **k: called.append(1), types.SimpleNamespace(load=lambda id: None),
                               {"inputs": {"video": "gone"}, "parameters": {}, "job_id": "job"})

    assert response.status_code == 404
    assert json.loads(response.body)["error"]["type"] == "input_not_found"
    assert called == []


# -- analyser -> Ray Serve -----------------------------------------------------------------------------------------

def http_response(status_code, body):
    text = body if isinstance(body, str) else json.dumps(body)
    response = requests.Response()
    response.status_code = status_code
    response._content = text.encode()
    return response


@pytest.mark.parametrize("response, error_type", [
    (http_response(500, {"error": {"type": "plugin_failed", "message": "ValueError: bad frame"}}), "plugin_failed"),
    (http_response(404, {"error": {"type": "input_not_found", "message": "input video"}}), "input_not_found"),
    (http_response(500, "Internal Server Error"), "plugin_failed"),
    (http_response(200, "not json"), "invalid_response"),
    (http_response(200, ["a"]), "invalid_response"),
], ids=["plugin_error", "missing_input", "ray_plain_500", "not_json", "not_a_dict"])
def test_a_failed_ray_answer_raises_its_cause(response, error_type):
    with pytest.raises(PluginJobError) as failure:
        read_plugin_response(response)
    assert failure.value.type == error_type


def test_a_ray_answer_with_outputs_is_returned():
    assert read_plugin_response(http_response(200, {"tracklets": "d1"})) == {"tracklets": "d1"}


@pytest.fixture
def manager(monkeypatch):
    monkeypatch.setattr(ray_plugin.AnalyserPluginManager, "find", lambda self, path=None: None)
    return ray_plugin.AnalyserPluginManager({"host": "inference_ray", "port": 8010, "status_port": 52365})


def failing_session(exc):
    def post(*args, **kwargs):
        raise exc
    return types.SimpleNamespace(post=post)


@pytest.mark.parametrize("status, error_type", [
    ([], "plugin_not_deployed"),
    ([{"plugin": "x", "route": "/x", "is_running": False}], "plugin_not_deployed"),
])
def test_a_plugin_without_a_running_application_is_not_called(manager, monkeypatch, status, error_type):
    monkeypatch.setattr(manager, "plugin_status", lambda: status)
    with pytest.raises(PluginJobError) as failure:
        manager("x", inputs={}, data_manager=None, session=failing_session(AssertionError("called")))
    assert failure.value.type == error_type


@pytest.mark.parametrize("exc, cancelled, error_type", [
    (requests.ReadTimeout("read timed out"), False, "inference_timeout"),
    (requests.ConnectionError("refused"), False, "inference_unreachable"),
    (requests.ConnectionError("session closed"), True, "cancelled"),
])
def test_a_failed_ray_call_raises_its_cause(manager, monkeypatch, exc, cancelled, error_type):
    monkeypatch.setattr(manager, "plugin_status", lambda: [{"plugin": "x", "route": "/x", "is_running": True}])
    cancel_event = threading.Event()
    session = failing_session(exc)
    if cancelled:
        # abort_plugin() sets the event, then closes the session the call is blocked in
        session = types.SimpleNamespace(post=lambda *a, **k: (cancel_event.set(), failing_session(exc).post())[1])

    with pytest.raises(PluginJobError) as failure:
        manager("x", inputs={}, data_manager=None, session=session, cancel_event=cancel_event)
    assert failure.value.type == error_type


# -- analyser job ---------------------------------------------------------------------------------------------------

class FakePlugins:
    """AnalyserPluginManager's interface, without Ray."""

    def __init__(self, result=None, error=None):
        self.result, self.error, self.calls = result, error, 0

    def plugin_status(self):
        return [{"plugin": "p", "is_running": True, "provides": ["text"], "requires": [], "version": "1"}]

    def __call__(self, **kwargs):
        self.calls += 1
        if self.error:
            raise self.error
        return self.result


def job_args(params, cancel_event=None):
    return {"params": params, "shared": {}, "cancel_event": cancel_event or threading.Event(),
            "session_holder": {}, "id": "job-1"}


@pytest.fixture
def commune(monkeypatch):
    """Commune with only its job bookkeeping; progress is not read from Valkey."""
    monkeypatch.setattr(server, "read_progress", lambda job_id: None)
    monkeypatch.setattr(server, "clear_progress", lambda job_id: None)
    commune = Commune.__new__(Commune)
    commune.futures = []
    return commune


def status_of(commune, future):
    commune.futures.append({"id": "job-1", "future": future, "shared": {"status": Status.RUNNING}})
    return commune.get_plugin_status(analyser_pb2.GetPluginStatusRequest(id="job-1"), None)


def run_job(monkeypatch, plugins, params, cancel_event=None, data=None):
    monkeypatch.setattr(server, "plugin_manager", plugins, raising=False)
    monkeypatch.setattr(server, "data_manager", types.SimpleNamespace(load=lambda id: data), raising=False)
    with ThreadPoolExecutor(1) as pool:
        future = pool.submit(server.run_plugin, job_args(params, cancel_event))
    return future  # leaving the block waited for it


def test_a_plugin_failure_is_reported_as_error_with_its_cause(commune, monkeypatch):
    future = run_job(monkeypatch, FakePlugins(error=PluginJobError("plugin_failed", "ValueError: bad frame")),
                     {"plugin": "p"})

    response = status_of(commune, future)

    assert (response.status, response.error_type, response.error_message) == (
        Status.ERROR, "plugin_failed", "ValueError: bad frame")
    assert list(response.outputs) == []


def test_a_missing_input_is_an_error_not_an_empty_result(commune, monkeypatch):
    """It used to answer DONE with no outputs."""
    plugins = FakePlugins(result={"text": "d1"})
    future = run_job(monkeypatch, plugins, {"plugin": "p", "inputs": [{"name": "video", "id": "gone"}]})

    response = status_of(commune, future)

    assert (response.status, response.error_type) == (Status.ERROR, "input_not_found")
    assert plugins.calls == 0


def test_a_job_cancelled_before_it_ran_is_an_error(commune, monkeypatch):
    cancel_event = threading.Event()
    cancel_event.set()
    future = run_job(monkeypatch, FakePlugins(result={"text": "d1"}), {"plugin": "p"}, cancel_event)

    assert status_of(commune, future).error_type == "cancelled"


def test_a_job_cancelled_while_queued_is_an_error(commune):
    future = Future()
    future.cancel()

    response = status_of(commune, future)

    assert (response.status, response.error_type) == (Status.ERROR, "cancelled")


def test_an_unexpected_exception_is_an_internal_error(commune, monkeypatch, caplog):
    future = run_job(monkeypatch, FakePlugins(error=KeyError("version")), {"plugin": "p"})

    response = status_of(commune, future)

    assert (response.status, response.error_type) == (Status.ERROR, "internal_error")
    assert "KeyError" in response.error_message
    assert any(r.exc_info for r in caplog.records if "job-1" in r.getMessage())


def test_a_successful_job_is_done_with_its_outputs(commune, monkeypatch):
    future = run_job(monkeypatch, FakePlugins(result={"text": "d1"}), {"plugin": "p"})

    response = status_of(commune, future)

    assert response.status == Status.DONE
    assert [(o.name, o.id) for o in response.outputs] == [("text", "d1")]


def test_the_analyser_runs_plugins_without_a_result_cache(tmp_path):
    """`--no_cache`: the wrapper used names it only set when a cache was configured (NameError)."""
    plugins = FakePlugins(result={"text": "d1"})
    wrapper = AnalyserCacheWrapper(plugins, cache=None)

    assert wrapper(plugin="p", inputs={}, parameters={}, data_manager=None, callbacks=[]) == {"text": "d1"}


def test_an_upload_that_fails_before_storing_reports_data_loss():
    """The error path read `data.id` although `data` was never assigned (UnboundLocalError)."""
    def broken_stream(request_iterator):
        raise OSError("disk full")

    commune = Commune.__new__(Commune)
    commune.managers = {"data_manager": types.SimpleNamespace(load_data_from_stream=broken_stream)}
    context = types.SimpleNamespace(code=None, details=None)
    context.set_code = lambda code: setattr(context, "code", code)
    context.set_details = lambda details: setattr(context, "details", details)

    response = commune.upload_data(iter([]), context)

    assert response.success is False
    assert "disk full" in context.details


# -- backend --------------------------------------------------------------------------------------------------------

@pytest.fixture
def run(db):
    return make_run(make_video(make_user()), status=PluginRun.STATUS_RUNNING)


def poll(run, monkeypatch, status):
    from backend.utils import analyser_client

    monkeypatch.setattr(analyser_client, "cancellation_watcher", lambda *a, **k: nullcontext(None))
    client = analyser_client.TaskAnalyserClient(host="localhost", port=1, plugin_run_db=run)
    monkeypatch.setattr(client, "get_plugin_status", lambda job_id: status)
    return client.get_plugin_results("job-1")


def test_an_analyser_error_is_recorded_on_the_run(run, monkeypatch, caplog):
    """The cause becomes the run's failure_reason; the analyser's text (it may hold paths) only goes to the log."""
    status = Status(status=Status.ERROR, error_type="plugin_failed", error_message="ValueError: /models/x.pth")

    assert poll(run, monkeypatch, status) is None

    run.refresh_from_db()
    assert run.status == PluginRun.STATUS_ERROR
    assert run.failure_reason["type"] == "analyser_plugin_failed"
    assert "/models" not in json.dumps(run.failure_reason)
    [event] = [r for r in caplog.records if r.msg == "analyser.job.failed"]
    assert event.levelno == logging.ERROR
    assert event.log_fields["error"] == "ValueError: /models/x.pth"


def test_an_unknown_analyser_cause_is_still_recorded(run, monkeypatch):
    poll(run, monkeypatch, Status(status=Status.ERROR, error_type="something_new"))

    run.refresh_from_db()
    assert run.failure_reason == {"type": "analyser_error", "message": "The analysis failed",
                                  "details": {"cause": "something_new"}}


def test_a_job_the_analyser_lost_is_recorded(run, monkeypatch):
    """The analyser keeps jobs in memory; after a restart it answers UNKNOWN."""
    poll(run, monkeypatch, Status(status=Status.UNKNOWN))

    run.refresh_from_db()
    assert (run.status, run.failure_reason["type"]) == (PluginRun.STATUS_ERROR, "analyser_job_lost")


def stub_client(run, result):
    return types.SimpleNamespace(plugin_run_db=run, run_plugin=lambda *a, **k: "job-1",
                                 get_plugin_results=lambda **k: result, download_data=lambda id: id)


def test_a_failed_job_raises_the_reason_recorded_on_the_run(run):
    """Tasks no longer get None and crash on it (TypeError/KeyError reported as internal_error)."""
    run.failure_reason = {"type": "analyser_plugin_failed", "message": "...", "details": {}}

    with pytest.raises(TaskFailure) as failure:
        Task().run_analyser(stub_client(run, None), "object_tracker", outputs=["tracklets"])
    assert failure.value.type == "analyser_plugin_failed"


def test_a_job_without_an_expected_output_fails_the_task(run):
    result = types.SimpleNamespace(outputs=[types.SimpleNamespace(name="other", id="d1")])

    with pytest.raises(TaskFailure) as failure:
        Task().run_analyser(stub_client(run, result), "object_tracker", outputs=["tracklets"], downloads=["tracklets"])
    assert failure.value.type == "analyser_missing_output"
    assert failure.value.details == {"outputs": "tracklets"}


def test_a_failed_job_of_a_deleted_run_returns_none(run):
    """A deleted run was cancelled: the task stops quietly, as before."""
    PluginRun.objects.filter(id=run.id).delete()

    assert Task().run_analyser(stub_client(run, None), "object_tracker", outputs=["tracklets"]) is None
