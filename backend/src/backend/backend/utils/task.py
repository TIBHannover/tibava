import logging
from typing import Any, Dict, List, Optional, Tuple

from backend.log_context import log_event
from backend.models import PluginRun, PluginRunResult, Video, Timeline, TrackingData
from backend.utils import media_path_to_file
from ..utils.analyser_client import TaskAnalyserClient


logger = logging.getLogger(__name__)


class TaskFailure(Exception):
    """A plugin run failure the user can act on; stored as the run's failure_reason.

    "type" is a stable snake_case code the frontend translates; "message" is the English text and
    "details" the values it was built from (e.g. counts), so translations can fill them in. Other
    exceptions are reported as "internal_error" without their text.
    """

    def __init__(self, type: str, message: str, **details):
        super().__init__(message)
        self.type = type
        self.message = message
        self.details = details

    def to_dict(self) -> Dict:
        return {"type": self.type, "message": self.message, "details": self.details}


class Task:
    # Ray Serve plugins this task calls through run_analyser(); the plugin is only offered
    # and accepted when all of them are deployed (backend/plugin_catalogue.py).
    ray_plugins: tuple = ()

    def __init__(self):
        pass

    def __call__(self):
        pass

    def upload_video(self, client: TaskAnalyserClient, video: Video) -> str:
        video_file = media_path_to_file(video.file.hex, video.ext)
        data_id = client.upload_file(video_file)
        return data_id
    
    def upload_td(self, client: TaskAnalyserClient, file_hex: str, file_ext: str) -> tuple[str, str]:
        td_file = media_path_to_file(file_hex, file_ext)
        return client.upload_file(td_file)

    @staticmethod
    def _record_provenance(plugin_run, ray_plugin, models=None):
        """Append the Ray plugin, its deployed version and the SHA-256 of the model files it was
        given ({path: sha256}, None for a file the analyser could not read) to plugin_run.provenance."""
        if plugin_run is None:
            return
        from backend.plugin_catalogue import deployed_ray_plugins

        deployed = deployed_ray_plugins() or {}
        entry = {"ray_plugin": ray_plugin, "version": deployed.get(ray_plugin)}
        if models:
            entry["models"] = {path: digest or None for path, digest in sorted(models.items())}
        try:
            current = PluginRun.objects.filter(id=plugin_run.id).values_list("provenance", flat=True).first() or []
            PluginRun.objects.filter(id=plugin_run.id).update(provenance=[*current, entry])
            plugin_run.provenance = [*current, entry]
        except Exception:
            logger.warning("Could not record provenance for plugin run %s", plugin_run.id, exc_info=True)

    def run_analyser(
        self,
        client: TaskAnalyserClient,
        analyser: str,
        parameters: Dict = None,
        inputs: Dict = None,
        outputs: List = None,
        downloads: List = None,
        plugin_run: PluginRun = None,
        progress_range: tuple = None,
    ) -> Optional[Tuple[Dict[str, str], Dict[str, Any]]]:
        """Run `analyser` and wait for it: ({output: data id} for `outputs`, {output: data} for `downloads`).

        Returns None only when the run was deleted meanwhile (cancelled). A failed job raises
        TaskFailure: the reason analyser_client recorded on the run, or analyser_missing_output
        when the job ended without an output asked for.
        """
        if parameters is None: parameters = {}
        if inputs is None: inputs = {}
        if outputs is None: outputs = []
        if downloads is None: downloads = []

        job_id = client.run_plugin(
            analyser,
            [{"name": k, "id": v} for k, v in inputs.items()],
            [{"name": k, "value": v} for k, v in parameters.items() if v is not None],
        )
        if job_id is None:
            # the gRPC call failed; TaskAnalyserClient logged it and marked the run ERROR
            return self._no_result(client, plugin_run, analyser, job_id)
        log_event(logger, "analyser.job.start", job_id=job_id, analyser=analyser)

        result = client.get_plugin_results(
            job_id=job_id,
            plugin_run_db=plugin_run,
            progress_range=progress_range,
        )
        if result is None:
            return self._no_result(client, plugin_run, analyser, job_id)

        missing = sorted({*outputs, *downloads} - {output.name for output in result.outputs})
        if missing:
            log_event(logger, "analyser.job.missing_output", level=logging.ERROR,
                      job_id=job_id, analyser=analyser, outputs=missing)
            raise TaskFailure("analyser_missing_output", "The analysis finished without all of its results",
                              outputs=", ".join(missing))

        self._record_provenance(plugin_run or getattr(client, "plugin_run_db", None), analyser,
                                dict(getattr(result, "model_sha256", None) or {}))

        result_ids = {}
        for output in result.outputs:
            if output.name in outputs:
                result_ids[output.name] = output.id

        download_data = {}
        for output in result.outputs:
            if output.name in downloads:
                data = client.download_data(output.id)
                download_data[output.name] = data
        return result_ids, download_data

    @staticmethod
    def _no_result(client, plugin_run, analyser, job_id):
        """None if the run was deleted meanwhile; else raises the failure recorded on the run."""
        run = plugin_run or getattr(client, "plugin_run_db", None)
        # no result after a cancel is expected; analyser_client logged why
        deleted = run is not None and not PluginRun.objects.filter(id=run.id).exists()
        log_event(logger, "analyser.job.no_result", level=logging.INFO if deleted else logging.ERROR,
                  job_id=job_id, analyser=analyser, run_deleted=deleted)
        if deleted:
            return None
        reason = (run.failure_reason if run is not None else None) or {}
        failure = TaskFailure(reason.get("type") or "analyser_error", reason.get("message") or "The analysis failed")
        failure.details = dict(reason.get("details") or {})
        raise failure
