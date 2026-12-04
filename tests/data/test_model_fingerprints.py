"""The result cache and provenance identify model files by content, not only by path.

A checkpoint replaced under the same name (INFRA.md plans this for the SAHI ball model)
changes results without changing any parameter. Before, the cache kept answering with
results from the old weights.
"""
import hashlib
import os
import threading
import types
from concurrent.futures import ThreadPoolExecutor

import pytest

from analyser import server
from analyser.server import AnalyserCacheWrapper, Commune
from interface import analyser_pb2
from utils.cache import get_hash_for_plugin
from utils.model_paths import model_files, model_fingerprints


@pytest.fixture
def root(tmp_path):
    (tmp_path / "yolox").mkdir()
    return tmp_path


def write(path, content, mtime=None):
    path.write_bytes(content)
    if mtime is not None:
        os.utime(path, ns=(mtime, mtime))
    return str(path)


def test_model_files_are_found_anywhere_in_the_parameters(root):
    parameters = {
        "detector_params": {"checkpoint": f"{root}/yolox/a.pth", "model_path": "yolox-x"},
        "reid_model": {"model_path": f"{root}/reid/b.pth"},
        "presets": [f"{root}/c.pt", "other"],
        "threshold": 0.5,
    }
    assert model_files(parameters, str(root)) == [f"{root}/c.pt", f"{root}/reid/b.pth", f"{root}/yolox/a.pth"]


def test_a_fingerprint_is_the_sha256_of_the_file(root):
    path = write(root / "yolox" / "a.pth", b"weights")

    assert model_fingerprints({"checkpoint": path}, str(root)) == {path: hashlib.sha256(b"weights").hexdigest()}


def test_a_file_replaced_under_the_same_name_gets_a_new_fingerprint(root):
    path = write(root / "yolox" / "a.pth", b"old weights", mtime=1_000_000_000_000_000_000)
    before = model_fingerprints({"checkpoint": path}, str(root))

    write(root / "yolox" / "a.pth", b"new weights", mtime=1_000_000_001_000_000_000)

    assert model_fingerprints({"checkpoint": path}, str(root)) != before


@pytest.mark.parametrize("name", ["missing.pth", "yolox", "../outside.pth"], ids=["missing", "directory", "outside"])
def test_a_file_that_cannot_be_fingerprinted_is_marked_empty(root, name):
    (root.parent / "outside.pth").write_bytes(b"x")
    path = f"{root}/{name}"

    assert model_fingerprints({"checkpoint": path}, str(root)) == {path: ""}


def test_the_cache_key_of_a_plugin_without_model_files_is_unchanged():
    """Adding `models` must not flush the cache of every model-free plugin."""
    old_key = get_hash_for_plugin(plugin="p", output="o", version="1", parameters={"a": 1}, inputs=["i"], config={})

    assert get_hash_for_plugin(plugin="p", output="o", version="1", parameters={"a": 1}, inputs=["i"],
                               config={}, models={}) == old_key


def test_the_cache_key_depends_on_the_model_content():
    key = dict(plugin="p", output="o", version="1", parameters={"checkpoint": "/models/a.pth"}, inputs=["i"])

    assert (get_hash_for_plugin(**key, models={"/models/a.pth": "old"})
            != get_hash_for_plugin(**key, models={"/models/a.pth": "new"}))


# -- analyser result cache ------------------------------------------------------------------------------------------

class DictCache:
    def __init__(self):
        self.entries = {}

    def get(self, key):
        return self.entries.get(key)

    def set(self, key, value):
        self.entries[key] = value


class CountingPlugins:
    def __init__(self):
        self.calls = 0

    def plugin_status(self):
        return [{"plugin": "p", "is_running": True, "provides": ["text"], "requires": [], "version": "1"}]

    def __call__(self, inputs, data_manager, **kwargs):
        self.calls += 1
        return {"text": f"d{self.calls}"}


@pytest.fixture
def wrapper():
    plugins = CountingPlugins()
    return AnalyserCacheWrapper(plugins, cache=DictCache()), plugins


def call(wrapper, models):
    data_manager = types.SimpleNamespace(exists=lambda data_id: True)
    return wrapper(plugin="p", inputs={}, parameters={"checkpoint": "/models/a.pth"}, data_manager=data_manager,
                   callbacks=[], models=models)


def test_a_replaced_checkpoint_is_not_answered_from_the_cache(wrapper):
    wrapper, plugins = wrapper
    call(wrapper, {"/models/a.pth": "old"})
    assert call(wrapper, {"/models/a.pth": "old"}) == {"text": "d1"} and plugins.calls == 1  # cached

    assert call(wrapper, {"/models/a.pth": "new"}) == {"text": "d2"}
    assert plugins.calls == 2


def test_a_run_with_an_unreadable_model_file_bypasses_the_cache(wrapper):
    """Without the content the key can't tell old weights from new ones: neither read nor write."""
    wrapper, plugins = wrapper
    call(wrapper, {"/models/a.pth": ""})
    call(wrapper, {"/models/a.pth": ""})

    assert plugins.calls == 2
    assert wrapper.cache.entries == {}


def test_a_finished_job_reports_the_fingerprints(monkeypatch):
    """The analyser hashes the files its parameters name and sends them with the outputs."""
    monkeypatch.setattr(server, "read_progress", lambda job_id: None)
    monkeypatch.setattr(server, "clear_progress", lambda job_id: None)
    monkeypatch.setattr(server, "plugin_manager", lambda **kwargs: {"text": "d1"}, raising=False)
    monkeypatch.setattr(server, "data_manager", None, raising=False)
    params = {"plugin": "p", "parameters": [{"name": "checkpoint", "value": "/models/none.pth", "type": "STRING_TYPE"}]}
    with ThreadPoolExecutor(1) as pool:
        future = pool.submit(server.run_plugin, {"params": params, "shared": {}, "cancel_event": threading.Event(),
                                                 "session_holder": {}, "id": "job-1"})
    commune = Commune.__new__(Commune)
    commune.futures = [{"id": "job-1", "future": future, "shared": {}}]

    response = commune.get_plugin_status(analyser_pb2.GetPluginStatusRequest(id="job-1"), None)

    assert response.status == analyser_pb2.GetPluginStatusResponse.DONE
    assert dict(response.model_sha256) == {"/models/none.pth": ""}  # no /models folder in the tests
