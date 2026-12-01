import logging
import traceback
import sys
import os
import json
import uuid
from celery import shared_task
from celery.exceptions import MaxRetriesExceededError, Retry
from django.conf import settings
from django.utils import timezone
from typing import Any, Dict, List, Optional, Type
from rest_framework import serializers

from backend.models import (
    PluginRun,
    PluginRunResult,
    Video,
    SportVidUser,
)
from backend.log_context import log_context, log_event
from backend.plugin_uploads import remove_uploaded_files
from backend.utils.events import publish_plugin_run
from backend.utils.task import TaskFailure
from data import DataManager


logger = logging.getLogger(__name__)


def _failure_reason(plugin_run, exc):
    """The failure_reason for a run that raised exc. A reason recorded earlier in the run (e.g. the
    analyser timeout in analyser_client.py) is the root cause and is kept.
    """
    if plugin_run.failure_reason:
        return plugin_run.failure_reason
    if isinstance(exc, TaskFailure):
        return exc.to_dict()
    return {"type": "internal_error"}


def _mark_running(plugin_run):
    """Move a still-queued run to RUNNING with a sliver of progress and push it live.
    Uses .update() (no post_save) so the event has to be sent explicitly.
    """
    if plugin_run is None or plugin_run.status == PluginRun.STATUS_RUNNING:
        return
    PluginRun.objects.filter(id=plugin_run.id).update(
        status=PluginRun.STATUS_RUNNING,
        progress=max(plugin_run.progress or 0.0, 0.01),
        update_date=timezone.now(),
    )
    plugin_run.status = PluginRun.STATUS_RUNNING
    plugin_run.progress = max(plugin_run.progress or 0.0, 0.01)
    try:
        publish_plugin_run(plugin_run)
    except Exception:
        logger.warning("Failed to publish plugin run RUNNING event", exc_info=True)


# How often and how long a run waits for its video's HLS conversion (as long as the conversion may take).
CONVERSION_POLL_SECONDS = 10
CONVERSION_MAX_RETRIES = settings.HLS_CONVERSION_TIMEOUT // CONVERSION_POLL_SECONDS


def _mark_waiting(plugin_run):
    """Show a run that waits for its video's conversion as WAITING (once) and push it live."""
    if plugin_run.status == PluginRun.STATUS_WAITING:
        return
    PluginRun.objects.filter(id=plugin_run.id).update(status=PluginRun.STATUS_WAITING, update_date=timezone.now())
    plugin_run.status = PluginRun.STATUS_WAITING
    try:
        publish_plugin_run(plugin_run)
    except Exception:
        logger.warning("Failed to publish plugin run WAITING event", exc_info=True)


def _recordable_parameters(parameters):
    """Validated parameters as stored on the PluginRun.

    Uploaded files are recorded by their original name only; their temporary paths
    mean nothing after the run.
    """
    recorded = dict(parameters or {})
    files = recorded.pop("_files", None)
    if files:
        recorded["_files"] = {name: info.get("value") for name, info in files.items()}
    return recorded


def build_task_payload(plugin, parameters, video, user, plugin_run=None, dry_run=False, kwargs=None):
    """The argument of the run_plugin task. Also used to start an interrupted run again
    (backend/plugin_runs.py), so both paths enqueue the same shape."""
    return {
        "plugin": plugin,
        "parameters": parameters,
        "video": str(video.id),
        "user": str(user.id),
        "plugin_run": str(plugin_run.id) if plugin_run else None,
        "dry_run": dry_run,
        "kwargs": kwargs or {},
    }


def _request_parameters(parameters):
    """The submitted parameters as stored in PluginRun.request_parameters, or None if the run
    cannot be started again from them (uploaded files, values that are not JSON)."""
    if parameters.get("_files"):
        return None
    try:
        # an empty "_files" (plugin/run/new without uploads) stays, so the replay is the same call
        return json.loads(json.dumps(parameters))
    except (TypeError, ValueError):
        return None


class PluginManager:
    _plugins: Dict[str, Type] = {}
    _serializers: Dict[str, Type] = {}

    def __init__(self, **kwargs):
        super().__init__(**kwargs)

    @classmethod
    def export_plugin(cls, name: str):
        def export_helper(plugin_cls: Type):
            if name in cls._plugins:
                raise ValueError(f"Plugin '{name}' is already registered")
            cls._plugins[name] = plugin_cls
            # the name a task is run under, for tasks that record what computed a result
            plugin_cls.plugin_name = name
            return plugin_cls
        return export_helper

    @classmethod
    def export_serializer(cls, name: str):
        def export_helper(serializer_cls: Type):
            if name in cls._serializers:
                raise ValueError(f"Serializer for plugin '{name}' is already registered")
            cls._serializers[name] = serializer_cls
            return serializer_cls
        return export_helper

    @staticmethod
    def _stringify_uuids(value: Any) -> Any:
        """ DRF's UUIDField yields a native uuid.UUID in validated_data.
        However, the analyser gRPC client only knows how to serialize bool/int/float/str/dict param values.
        An unconverted UUID trips its "unsupported type" path.
        """
        if isinstance(value, uuid.UUID):
            return value.hex
        if isinstance(value, dict):
            return {k: PluginManager._stringify_uuids(v) for k, v in value.items()}
        if isinstance(value, list):
            return [PluginManager._stringify_uuids(v) for v in value]
        return value

    @classmethod
    def validate_parameters(cls, plugin: str, parameters: Dict[str, Any]) -> Dict[str, Any]:
        parameters = parameters or {}
        
        # logging.error(f'pre validation params: {parameters}')

        serializer_cls = cls.get_serializer(plugin)
        if serializer_cls is None: return parameters

        serializer = serializer_cls(data=parameters or {})
        serializer.is_valid(raise_exception=True)
        val_params = cls._stringify_uuids(dict(serializer.validated_data))
        # uploaded files (set by plugin/run/new, not a client parameter) aren't serializer fields
        if "_files" in parameters:
            val_params["_files"] = parameters["_files"]

        # logging.error(f'validated params: {val_params}')

        return val_params

    def __contains__(self, plugin: str) -> bool:
        return plugin in self._plugins

    @classmethod
    def has_plugin(cls, plugin: str) -> bool:
        return plugin in cls._plugins

    @classmethod
    def has_serializer(cls, plugin: str) -> bool:
        return plugin in cls._serializers

    @classmethod
    def get_plugin(cls, plugin: str) -> Optional[Type]:
        return cls._plugins.get(plugin)

    @classmethod
    def get_serializer(cls, plugin: str) -> Optional[Type]:
        return cls._serializers.get(plugin)

    @classmethod
    def get_plugin_or_raise(cls, plugin: str) -> Type:
        plugin_cls = cls.get_plugin(plugin)
        if plugin_cls is None:
            raise KeyError(f"Unknown plugin '{plugin}'")
        return plugin_cls

    @classmethod
    def get_serializer_or_raise(cls, plugin: str) -> Type:
        serializer_cls = cls.get_serializer(plugin)
        if serializer_cls is None:
            raise KeyError(f"No serializer registered for plugin '{plugin}'")
        return serializer_cls

    @classmethod
    def list_plugins(cls) -> List[str]:
        return sorted(cls._plugins.keys())

    def run(
        self,
        plugin: str,
        video: Video,
        user: SportVidUser,
        parameters: Optional[Dict[str, Any]] = None,
        run_async: bool = True,
        dry_run: bool = False,
        **kwargs,
    ):
        parameters = parameters or {}
        
        if plugin not in self._plugins:
            return {"status": False, "error": "unknown_plugin"}

        logger.info(
            'User "%s" has started plugin "%s" with parameters %s',
            user.username,
            plugin,
            parameters,
        )

        try:
            validated_parameters = self.validate_parameters(plugin, parameters)
        except serializers.ValidationError:
            raise
            
        result = { "status": True }
        plugin_run = None
        if not dry_run:
            plugin_run = PluginRun.objects.create(
                video=video,
                type=plugin,
                status=PluginRun.STATUS_QUEUED,
                parameters=_recordable_parameters(validated_parameters),
                request_parameters=_request_parameters(parameters),
            )
            # Returns the plugin_run_id (hex) for the frontend to track the run.
            result["plugin_run_id"] = plugin_run.id.hex
            # API response for starting a plugin run includes full plugin_run entry.
            result["entry"] = plugin_run.to_dict()

        task_payload = build_task_payload(plugin, validated_parameters, video, user, plugin_run, dry_run, kwargs)

        if run_async:
            task = run_plugin.apply_async(args=[task_payload])
            if plugin_run is not None:
                PluginRun.objects.filter(id=plugin_run.id).update(task_id=task.id)
            return result

        _mark_running(plugin_run)
        try:
            plugin_result = self._plugins[plugin]()(
                validated_parameters,
                user=user,
                video=video,
                plugin_run=plugin_run,
                dry_run=dry_run,
                **kwargs,
            )
            if plugin_run is not None:
                plugin_run.progress = 1.0
                plugin_run.eta_seconds = None
                plugin_run.status = PluginRun.STATUS_DONE
                plugin_run.save()

            # creates cached files for all plugin run results
            manager = DataManager("/predictions/")

            generate_plugin_run_result_cache(
                manager, plugin_result.get("plugin_run_results", [])
            )
            if plugin_result: result["result"] = plugin_result

        except Exception as e:
            logger.exception(f"Failed to run plugin {plugin}")
            if plugin_run is not None:
                plugin_run.eta_seconds = None
                plugin_run.status = PluginRun.STATUS_ERROR
                plugin_run.failure_reason = _failure_reason(plugin_run, e)
                plugin_run.save()
            result["status"] = False

        return result
    
    def __call__(self, *args, **kwargs):
        return self.run(*args, **kwargs)

    def get_results(self, analyse):
        if not hasattr(analyse, "type"):
            return None
        if analyse.type not in self._plugins:
            return None
        analyser = self._plugins[analyse.type]()
        if not hasattr(analyser, "get_results"):
            return {}
        return analyser.get_results(analyse)


def generate_plugin_run_result_cache(
    data_manager, plugin_run_result: List[str]
) -> None:
    for plugin_run_result_id in plugin_run_result:
        x = PluginRunResult.objects.get(id=plugin_run_result_id)
        cache_path = os.path.join(settings.DATA_CACHE_ROOT, f"{x.id}.json")
        cached = False
        try:
            if os.path.exists(cache_path):
                with open(cache_path, "r") as f:
                    cached = True
        except Exception:
            logger.exception("Cache reading failed")
        if cached: continue

        data = data_manager.load(x.data_id)
        if data is None: continue

        with data:
            result_dict = {**x.to_dict(), "data": data.to_dict()}
            try:
                with open(cache_path, "w") as f:
                    json.dump(result_dict, f)
                    logger.debug(f"Writing result {x.id} to cache")
            except Exception:
                logger.exception("Cache couldn't write")


def _save_run(plugin_run):
    """plugin_run.save() for a run that may have been deleted meanwhile; returns whether it still exists.

    A plain save() would insert a deleted row again, so this uses .update() (and sends the live event itself).
    task_id is left out so a later delete can still revoke the task."""
    plugin_run.update_date = timezone.now()
    fields = {
        f.attname: getattr(plugin_run, f.attname)
        for f in PluginRun._meta.concrete_fields
        if not f.primary_key and f.name != "task_id"
    }
    if not PluginRun.objects.filter(id=plugin_run.id).update(**fields):
        log_event(logger, "plugin_run.deleted_while_running",
                  status=PluginRun.STATUS.get(plugin_run.status, plugin_run.status).lower())
        return False
    try:
        publish_plugin_run(plugin_run)
    except Exception:
        logger.warning("Failed to publish plugin run event", exc_info=True)
    return True


def _hex(id):
    """The payload's UUID strings in the hex form the views and the conversion log."""
    try:
        return uuid.UUID(str(id)).hex if id else None
    except ValueError:
        return id


@shared_task(bind=True)
def run_plugin(self, args):
    with log_context(
        plugin=args.get("plugin"), plugin_run_id=_hex(args.get("plugin_run")),
        video_id=_hex(args.get("video")), task_id=self.request.id,
    ):
        retrying = False
        try:
            return _run_plugin(self, args)
        except Retry:
            retrying = True  # the same task comes back with the same files
            raise
        finally:
            if not retrying:
                remove_uploaded_files(args.get("parameters"))


def _run_plugin(self, args):
    plugin = args.get("plugin")
    parameters = args.get("parameters") or {}
    video = args.get("video")
    user = args.get("user")
    plugin_run = args.get("plugin_run")
    dry_run = args.get("dry_run")
    kwargs = args.get("kwargs") or {}

    video_db = Video.objects.get(id=video)
    user_db = SportVidUser.objects.get(id=user)
    
    # A run can be deleted at any point while this runs; the missing row is the signal (docs/components/backend/plugin-runs.md, Deleted runs).
    plugin_run_db = None
    if not dry_run and plugin_run is not None:
        try:
            plugin_run_db = PluginRun.objects.get(id=plugin_run)
        except PluginRun.DoesNotExist:
            # The run was deleted while its task was queued: exit without starting analyser work.
            logger.info("PluginRun %s deleted before it started, skipping", plugin_run)
            return
        # Wait as WAITING while the upload's HLS conversion still rewrites the video (before the in_scheduler guard).
        if video_db.status == Video.STATUS_PROCESSING:
            _mark_waiting(plugin_run_db)
            waited = args.get("conversion_retries", 0)
            try:
                self.retry(
                    args=[{**args, "conversion_retries": waited + 1}],
                    countdown=CONVERSION_POLL_SECONDS,
                    max_retries=CONVERSION_MAX_RETRIES,
                )
            except MaxRetriesExceededError:
                logger.error("Video %s still converting -- aborting %s", video_db.id.hex, plugin)
                plugin_run_db.status = PluginRun.STATUS_ERROR
                plugin_run_db.failure_reason = {
                    "type": "video_conversion_timeout",
                    "message": "The video was still being converted when the run gave up waiting",
                    "details": {"video_id": video_db.id.hex},
                }
                _save_run(plugin_run_db)
                return
        # Wait (Celery retry) until the runs this one takes as input are DONE; before the in_scheduler guard
        # (docs/components/backend/plugin-runs.md, Dependencies between runs).
        dependency_id = next(
            (
                parameters[name]
                for name in ("object_tracker_id", "object_tracker_run_id")
                if parameters.get(name)
            ),
            None,
        )
        if dependency_id:
            dependency_run = PluginRun.objects.filter(id=dependency_id).first()
            if dependency_run is not None and dependency_run.status != PluginRun.STATUS_DONE:
                if dependency_run.status in (PluginRun.STATUS_ERROR, PluginRun.STATUS_UNKNOWN):
                    logger.error(
                        "Dependency plugin run %s (%s) didn't finish -- aborting %s",
                        dependency_id, dependency_run.status, plugin,
                    )
                    plugin_run_db.status = PluginRun.STATUS_ERROR
                    plugin_run_db.failure_reason = {
                        "type": "dependency_failed",
                        "message": f"The {dependency_run.type} run this run depends on failed",
                        "details": {"plugin_run_id": dependency_run.id.hex, "plugin": dependency_run.type},
                    }
                    _save_run(plugin_run_db)
                    return
                try:
                    # ~30 minutes total (360 * 5s) before giving up. Celery counts every retry
                    # of this task, so the ones spent waiting for the conversion don't count.
                    self.retry(countdown=5, max_retries=360 + args.get("conversion_retries", 0))
                except MaxRetriesExceededError:
                    logger.error(
                        "Dependency plugin run %s never finished -- aborting %s",
                        dependency_id, plugin,
                    )
                    plugin_run_db.status = PluginRun.STATUS_ERROR
                    plugin_run_db.failure_reason = {
                        "type": "dependency_timeout",
                        "message": f"The {dependency_run.type} run this run depends on did not finish in time",
                        "details": {"plugin_run_id": dependency_run.id.hex, "plugin": dependency_run.type},
                    }
                    _save_run(plugin_run_db)
                    return

        if plugin_run_db.in_scheduler:
            logger.warning("Job was rescheduled and will be canceled")
            return

        plugin_run_db.in_scheduler = True
        if not _save_run(plugin_run_db):
            return

    plugin_cls = PluginManager.get_plugin(plugin)
    if plugin_cls is None:
        logger.error("Plugin run failed: unknown plugin '%s'", plugin)
        if plugin_run_db is not None:
            plugin_run_db.status = PluginRun.STATUS_ERROR
            plugin_run_db.failure_reason = {
                "type": "unknown_plugin",
                "message": f"Unknown plugin '{plugin}'",
                "details": {"plugin": plugin},
            }
            _save_run(plugin_run_db)
        return

    # RUNNING before the (possibly slow) video upload to the analyser, so the UI shows progress.
    _mark_running(plugin_run_db)

    try:
        plugin_result = plugin_cls()(
            parameters=parameters,
            user=user_db,
            video=video_db,
            plugin_run=plugin_run_db,
            dry_run=dry_run,
            **kwargs,
        )

        manager = DataManager("/predictions/")
        generate_plugin_run_result_cache(
            manager,
            plugin_result.get("plugin_run_results", []),
        )

        if plugin_run_db is not None:
            plugin_run_db.progress = 1.0
            plugin_run_db.eta_seconds = None
            plugin_run_db.status = PluginRun.STATUS_DONE
            _save_run(plugin_run_db)

    except Exception as e:
        if plugin_run_db is not None and not PluginRun.objects.filter(id=plugin_run_db.id).exists():
            # deleted while it ran: the failure is the cancel (no result) or the results losing their run
            log_event(logger, "plugin_run.deleted_while_running", error=type(e).__name__)
            return
        logger.exception("Plugin run failed for %s", plugin)
        if plugin_run_db is not None:
            plugin_run_db.eta_seconds = None
            plugin_run_db.status = PluginRun.STATUS_ERROR
            plugin_run_db.failure_reason = _failure_reason(plugin_run_db, e)
            _save_run(plugin_run_db)