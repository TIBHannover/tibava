"""Only plugins whose Ray plugins are deployed are offered and accepted (backend/plugin_catalogue.py).

The analyser reports which Ray plugins are deployed; a backend plugin is available only if every Ray plugin it
calls (Task.ray_plugins) is. The conftest fixture ``deployed_ray_plugins`` pretends all are deployed; tests delete
entries from it.
"""
import ast
import inspect
import json

import pytest

import backend.tasks  # noqa: F401  (registers the plugins for the parametrization below)
from backend.models import PluginRun
from backend.plugin_manager import PluginManager
from tests.factories import make_video


def run_new(client, video, plugin, parameters=None):
    return client.post("/plugin/run/new", json.dumps({"plugin": plugin, "video_id": video.id.hex,
                                                      "parameters": parameters or {}}),
                       content_type="application/json")


def test_available_lists_plugins_whose_ray_plugins_are_all_deployed(client, alice, deployed_ray_plugins):
    """calibration_lens_solve calls two Ray plugins; with one of them missing it is not offered, while
    calibration_static_dlt, which needs only the other, still is."""
    del deployed_ray_plugins["calibration_lens_solve"]
    plugins = client.get("/plugin/available").json()["plugins"]
    assert "object_tracker" in plugins and "calibration_static_dlt" in plugins
    assert "calibration_lens_solve" not in plugins


def test_unavailable_plugin_is_rejected_before_a_run_exists(client, alice, deployed_ray_plugins, enqueued_tasks):
    """Otherwise the run would sit in the queue and fail in the worker."""
    del deployed_ray_plugins["object_tracker"]
    r = run_new(client, make_video(alice), "object_tracker")
    assert (r.status_code, r.json()) == (400, {"status": "error", "type": "plugin_unavailable"})
    assert PluginRun.objects.count() == 0 and enqueued_tasks == []


def test_unknown_catalogue_keeps_the_old_behaviour(client, alice, monkeypatch, enqueued_tasks):
    """If the analyser can't be asked, nothing is filtered: plugins: null, and runs are accepted as before."""
    from backend import plugin_catalogue

    monkeypatch.setattr(plugin_catalogue, "deployed_ray_plugins", lambda: None)
    assert client.get("/plugin/available").json() == {"status": "ok", "plugins": None}
    assert run_new(client, make_video(alice), "object_tracker").json()["status"] == "ok"


def test_available_needs_a_login(client, db):
    assert client.get("/plugin/available").status_code == 401


@pytest.mark.real_catalogue
def test_unreachable_analyser_means_unknown(db, settings):
    """A down analyser is "don't know" (None), not "nothing deployed", which would hide every plugin."""
    from backend import plugin_catalogue

    settings.GRPC_HOST, settings.GRPC_PORT = "127.0.0.1", 1  # nothing listens there
    assert plugin_catalogue.deployed_ray_plugins() is None
    assert plugin_catalogue.available_plugins() is None


@pytest.mark.parametrize("plugin", sorted(PluginManager._plugins) or ["(none)"])
def test_declared_ray_plugins_match_the_task_code(plugin):
    """Guard: Task.ray_plugins must list exactly the Ray plugins its run_analyser() calls name, including the
    calls a subclass inherits from its base task (e.g. calibration_lens_solve). A missing entry would offer a
    plugin that can't run."""
    task_cls = PluginManager.get_plugin(plugin)
    modules = {inspect.getmodule(cls) for cls in task_cls.__mro__ if cls.__module__.startswith("backend.tasks.")}
    called = {
        node.args[1].value for module in modules for node in ast.walk(ast.parse(inspect.getsource(module)))
        if isinstance(node, ast.Call) and getattr(node.func, "attr", "") == "run_analyser"
        and len(node.args) > 1 and isinstance(node.args[1], ast.Constant)
    }
    assert set(task_cls.ray_plugins) == called
