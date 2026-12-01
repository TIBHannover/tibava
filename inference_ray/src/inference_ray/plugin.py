import logging
import os
import re
from typing import Dict, List, Any, Type, Callable

import importlib
import json
import requests
import uuid

from utils import convert_name
from utils.plugin import Plugin, Manager
from data import Data, DataManager

from packaging import version
from typing import Union, Dict, Any

# from inference_ray.callback import AnalyserPluginCallback

# Seconds one plugin call to Ray Serve may take (PLUGIN_RUN_TIMEOUT in .env, shared with
# the backend). Connecting and the status query must answer quickly.
PLUGIN_RUN_TIMEOUT = float(os.environ.get("PLUGIN_RUN_TIMEOUT", 12 * 3600))
RAY_CONNECT_TIMEOUT = 10
RAY_STATUS_TIMEOUT = 10


class PluginJobError(Exception):
    """Why an analyser job failed, reported to the backend as GetPluginStatusResponse.error_type
    and error_message.

    `type` is a snake_case cause: cancelled, input_not_found, plugin_not_deployed,
    inference_unreachable, inference_timeout, plugin_failed or invalid_response. `message` is
    for the logs and may hold internals (paths, exception texts).
    """

    def __init__(self, type: str, message: str):
        super().__init__(f"{type}: {message}")
        self.type = type
        self.message = message


def convert_name(name):
    s1 = re.sub("(.)([A-Z][a-z]+)", r"\1_\2", name)
    return re.sub("([a-z0-9])([A-Z])", r"\1_\2", s1).lower()


class AnalyserPluginCallback:
    def update(self, **kwargs):
        pass


class AnalyserProgressCallback(AnalyserPluginCallback):
    def __init__(self, shared_memory) -> None:
        self.shared_memory = shared_memory

    def update(self, progress=0.0, **kwargs):
        self.shared_memory["progress"] = progress


class ValkeyProgressCallback(AnalyserPluginCallback):
    """Publishes plugin progress to the shared valkey channel keyed by job_id, so the
    analyser's GetPluginStatus can report it back to the backend (utils.progress_channel).

    Throttled on the value delta so a per-frame callback on a long video doesn't hammer
    valkey; 1.0 is always flushed.
    """

    def __init__(self, job_id, min_delta: float = 0.01) -> None:
        self._job_id = job_id
        self._min_delta = min_delta
        self._last = -1.0

    def update(self, progress=0.0, **kwargs):
        try:
            progress = max(0.0, min(1.0, float(progress)))
        except (TypeError, ValueError):
            return
        if progress < 1.0 and progress - self._last < self._min_delta:
            return
        self._last = progress
        try:
            from utils.progress_channel import publish_progress

            publish_progress(self._job_id, progress)
        except Exception:
            logging.debug("ValkeyProgressCallback publish failed", exc_info=True)


class AnalyserPlugin(Plugin):
    @classmethod
    def __init_subclass__(
        cls,
        parameters: Dict[str, Any] = None,
        requires: Dict[str, Type[Data]] = None,
        provides: Dict[str, Type[Data]] = None,
        **kwargs,
    ):
        super().__init_subclass__(**kwargs)
        
        # logging.debug(f'{cls}, {parameters}, {requires}, {provides}')
        
        cls._requires = requires
        cls._provides = provides
        cls._parameters = parameters
        cls._name = convert_name(cls.__name__)

    def __init__(self, config: Dict = None):
        self._config = self._default_config
        if config is not None:
            self._config.update(config)

    @classmethod
    @property
    def requires(cls):
        return cls._requires

    @classmethod
    @property
    def provides(cls):
        return cls._provides

    @classmethod
    def update_callbacks(cls, callbacks: List[AnalyserPluginCallback], **kwargs):
        if callbacks is None or not isinstance(callbacks, (list, set)):
            return
        for x in callbacks:
            x.update(**kwargs)

    def __call__(
        self,
        inputs: Dict[str, Data],
        data_manager: DataManager,
        parameters: Dict = None,
        callbacks: Callable = None,
    ) -> Dict[str, Data]:
        input_parameters = dict(self._parameters or {})
        if parameters is not None:
            input_parameters.update(parameters)

        logging.info(f"[Plugin] {self._name} started.")
        result = self.call(inputs, data_manager, input_parameters, callbacks=callbacks)
        logging.info(f"[Plugin] {self._name} done.")
        
        return result


class AnalyserPluginManager(Manager):
    _plugins = {}

    def __init__(self, config: Dict = None, **kwargs):
        super().__init__(config, **kwargs)
        self.config = config
        if not self.config:
            self.config = {}

        if (
            self.config.get("status_port") is None
            or self.config.get("status_port") == ""
        ):
            self.status_base_url = f"http://{self.config.get('host')}"
        else:
            self.status_base_url = (
                f"http://{self.config.get('host')}:{self.config.get('status_port')}"
            )

        if self.config.get("port") is None or self.config.get("port") == "":
            self.base_url = f"http://{self.config.get('host')}"
        else:
            self.base_url = (
                f"http://{self.config.get('host')}:{self.config.get('port')}"
            )
        self.find()
        self.plugin_list = []

    @classmethod
    def export(cls, name):
        def export_helper(plugin):
            cls._plugins[name] = plugin
            return plugin

        return export_helper

    # TODO I am not sure if this is fine here
    def plugin_status(self):
        # print(f"{self.status_base_url}/api/serve/applications/", flush=True)
        try:
            status = requests.get(
                f"{self.status_base_url}/api/serve/applications/", timeout=RAY_STATUS_TIMEOUT
            ).json()
        except:
            logging.error("[AnalyserPluginMananger] Can't get status from ray server.")
            return []

        running_model_map = {}
        for _, app in status.get("applications", {}).items():
            model_name = (
                app.get("deployed_app_config", {}).get("args", {}).get("model", "")
            )
            route = app.get("deployed_app_config", {}).get("route_prefix", "")
            is_running = app.get("status", "DEPLOY_FAILED") == "RUNNING"
            if model_name in running_model_map:
                pass
            running_model_map[model_name] = {
                "plugin": model_name,
                "route": route,
                "is_running": is_running,
            }

        for name, plugin_cls in self._plugins.items():
            if name not in running_model_map:
                # logging.warning(f"Plugin {name} is not running")
                continue
            running_model_map[name].update(
                {
                    "requires": plugin_cls.requires,
                    "provides": plugin_cls.provides,
                    "version": plugin_cls.version,
                }
            )

        return list(running_model_map.values())

    def plugins(self):
        return self._plugins

    def find(self, path=None):
        if path is None:
            path = os.path.join(os.path.abspath(os.path.dirname(__file__)), "plugins")
        file_re = re.compile(r"(.+?)\.py$")
        for pl in os.listdir(path):
            match = re.match(file_re, pl)
            if match:
                importlib.import_module(
                    "inference_ray.plugins.{}".format(match.group(1))
                )

    def build_plugin(self, plugin: str, config: Dict = None) -> AnalyserPlugin:
        if plugin not in self._plugins:
            return None
        plugin_to_run = None
        for plugin_name, plugin_cls in self._plugins.items():
            if plugin_name == plugin:
                plugin_to_run = plugin_cls

        if plugin_to_run is None:
            logging.error(f"[AnalyserPluginManager] Plugin '{plugin}' not found.")
            return None

        return plugin_to_run(config)

    # TODO: Long-running plugin implementations should periodically check cancel_event
    # to exit early (the HTTP call itself has a timeout).
    def __call__(
        self,
        plugin: str,
        inputs: Dict[str, Data],
        data_manager: DataManager,
        parameters: Dict = None,
        callbacks: Callable = None,
        cancel_event=None,
        session=None,
        job_id=None,
    ) -> Dict[str, str]:
        """Run `plugin` on Ray Serve; returns its outputs {name: data id}.

        Raises PluginJobError when the call does not end with outputs.
        """
        if cancel_event is not None and cancel_event.is_set():
            raise PluginJobError("cancelled", "aborted before it started")

        plugins = {x["plugin"]: x for x in self.plugin_status()}

        if plugin not in plugins or not plugins[plugin].get("is_running"):
            # plugin_status() is also empty when Ray's status API does not answer
            raise PluginJobError("plugin_not_deployed", f"no running Ray application for '{plugin}'")

        plugin_to_run = plugins[plugin]

        # NOTE: Uses an injected HTTP session or the module-level requests object.
        # `session` (a requests.Session), when given, is what `abort_plugin()` closes
        # from another thread to force this call to unblock (see, analyser/server.py).
        # Falls back to the plain `requests` module for callers that don't need that
        # (e.g. the CLI client), which behaves the same for a single call.
        http = session if session is not None else requests

        # logging.info(f"{self.base_url}{plugin_to_run['route']}", flush=True)
        try:
            results = http.post(
                f"{self.base_url}{plugin_to_run['route']}",
                json={
                    "inputs": {x: y.id for x, y in inputs.items()},
                    "parameters": parameters,
                    # carried so the Ray deployment can report progress back over
                    # valkey under this id (see main.py / utils.progress_channel).
                    "job_id": job_id,
                },
                timeout=(RAY_CONNECT_TIMEOUT, PLUGIN_RUN_TIMEOUT),
            )
        except Exception as e:
            if cancel_event is not None and cancel_event.is_set():
                raise PluginJobError("cancelled", "aborted while running") from e
            if isinstance(e, requests.Timeout):
                raise PluginJobError("inference_timeout", f"no answer from Ray Serve: {e}") from e
            raise PluginJobError("inference_unreachable", f"calling Ray Serve failed: {e!r}") from e

        return read_plugin_response(results)


def read_plugin_response(response) -> Dict[str, str]:
    """The outputs in a Ray deployment's answer, or the PluginJobError it reports.

    A failed call carries {"error": {"type", "message"}} (inference_ray.main.error_response);
    other failures, e.g. Ray Serve's own plain-text 500, become plugin_failed.
    """
    try:
        data = response.json()
    except ValueError:
        data = None

    if not response.ok:
        error = data.get("error") if isinstance(data, dict) else None
        if isinstance(error, dict) and error.get("type"):
            raise PluginJobError(str(error["type"]), str(error.get("message", "")))
        raise PluginJobError("plugin_failed", f"HTTP {response.status_code}: {response.text[:500]}")

    if not isinstance(data, dict) or not all(isinstance(v, str) for v in data.values()):
        raise PluginJobError("invalid_response", f"expected {{output: data id}}, got {response.text[:500]}")
    return data
