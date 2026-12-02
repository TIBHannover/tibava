import json
import logging
import os
import sys
import traceback
import uuid
from dataclasses import dataclass
from typing import List, Optional

from celery import shared_task
from django.conf import settings
from django.utils import timezone
from tibava_data import DataManager

from backend.models import ExporterRun, Video

logger = logging.getLogger(__name__)


class Exporter:
    pass


@dataclass
class ExporterResult:
    name: Optional[str] = None
    file: Optional[uuid.UUID] = None
    format: Optional[str] = None
    error: Optional[str] = None


class ExporterManager:
    _plugins = {}
    _parser = {}

    def __init__(self):
        self._exporters = {}

    @classmethod
    def export_parser(cls, name):
        def export_helper(parser):
            cls._parser[name] = parser
            return parser

        return export_helper

    @classmethod
    def export_plugin(cls, name):
        def export_helper(plugin):
            cls._plugins[name] = plugin
            return plugin

        return export_helper

    def plugins(self):
        plugins = self._plugins
        if settings.PLUGIN_WHITELIST is not None:
            plugins = {
                x: y for x, y in plugins.items() if x in settings.PLUGIN_WHITELIST
            }

        if settings.PLUGIN_BLACKLIST is not None:
            plugins = {
                x: y for x, y in plugins.items() if x not in settings.PLUGIN_BLACKLIST
            }
        return plugins

    def __call__(
        self,
        plugin: str,
        video: Video,
        parameters: Optional[List] = None,
        # run_async: bool = True,
        # dry_run: bool = False,
        **kwargs,
    ):
        if parameters is None:
            parameters = []

        if plugin not in self.plugins():
            logging.error("Unknown exporter plugin")
            return {"status": False}

        logging.error(f"PARAMETERS: {parameters}")

        print(f"PARAMETERS: {parameters}", flush=True)
        if plugin in self._parser:
            parameters = self._parser[plugin]()(parameters)
        else:
            logging.warning(f"No parser available for plugin {plguin}")
            parameters = {}

        logging.error(f"PARAMETERS_parsed: {parameters}")
        exporter_run_db = ExporterRun.objects.create(
            video=video,
            type=plugin,
            name=kwargs.get("name") or f"{video.name}_{plugin}",
            parameters=parameters,
            status=ExporterRun.STATUS_QUEUED,
        )

        # Pass JSON-safe values (UUIDs as strings) for Celery serialization
        job = video_export.apply_async(
            (
                {
                    "plugin": plugin,
                    "parameters": parameters,
                    "video_id": str(video.id),
                    "exporter_run_id": str(exporter_run_db.id),
                    "kwargs": kwargs,
                },
            )
        )

        exporter_run_db.celery_task_id = job.id
        exporter_run_db.save(update_fields=["celery_task_id", "update_date"])

        print(job, flush=True)
        return {"status": True, "job_id": exporter_run_db.id}


@shared_task(bind=True, max_retries=None)
def video_export(self, args):
    print(args, flush=True)
    plugin = args.get("plugin")
    parameters = args.get("parameters")
    video_id = args.get("video_id")
    exporter_run_id = args.get("exporter_run_id")
    kwargs = args.get("kwargs") or {}

    video_db = Video.objects.get(id=video_id)
    exporter_run_db = ExporterRun.objects.get(id=exporter_run_id)

    # Guard against duplicate scheduling on worker reconnect
    if exporter_run_db.in_scheduler:
        logger.warning("Job was rescheduled and will be canceled")
        return

    exporter_run_db.in_scheduler = True
    exporter_run_db.celery_task_id = self.request.id
    exporter_run_db.status = ExporterRun.STATUS_RUNNING
    exporter_run_db.started_at = timezone.now()
    exporter_run_db.progress = 0.0
    exporter_run_db.save(
        update_fields=[
            "in_scheduler",
            "celery_task_id",
            "status",
            "started_at",
            "progress",
            "update_date",
        ]
    )

    exporter_manager = ExporterManager()

    try:
        exporter_result: ExporterResult = exporter_manager._plugins[plugin]()(
            parameters,
            video=video_db,
            exporter_run=exporter_run_db,
            **kwargs,
        )

        # Refresh in case the plugin updated progress or fields during execution
        exporter_run_db.refresh_from_db()

        if exporter_result is None:
            exporter_run_db.status = ExporterRun.STATUS_ERROR
            exporter_run_db.error_message = "Exporter plugin returned no result"
            exporter_run_db.completed_at = timezone.now()
            exporter_run_db.save(
                update_fields=["status", "error_message", "completed_at", "update_date"]
            )
            return

        if exporter_result.error:
            exporter_run_db.status = ExporterRun.STATUS_ERROR
            exporter_run_db.error_message = exporter_result.error
            exporter_run_db.completed_at = timezone.now()
            exporter_run_db.save(
                update_fields=["status", "error_message", "completed_at", "update_date"]
            )
            return

        if exporter_result.format:
            exporter_run_db.ext = exporter_result.format.lstrip(".")

        exporter_run_db.file = exporter_result.file

        exporter_run_db.status = ExporterRun.STATUS_DONE
        exporter_run_db.progress = 1.0
        exporter_run_db.error_message = None
        exporter_run_db.completed_at = timezone.now()
        exporter_run_db.save(
            update_fields=[
                "ext",
                "file",
                "status",
                "progress",
                "error_message",
                "completed_at",
                "update_date",
            ]
        )

    except Exception as e:
        logging.error(f"[Analyser] {repr(e)}")
        exc_type, exc_value, exc_traceback = sys.exc_info()
        traceback.print_exception(
            exc_type,
            exc_value,
            exc_traceback,
            limit=2,
            file=sys.stdout,
        )

        exporter_run_db.status = ExporterRun.STATUS_ERROR
        exporter_run_db.error_message = traceback.format_exc()
        exporter_run_db.completed_at = timezone.now()
        exporter_run_db.save(
            update_fields=["status", "error_message", "completed_at", "update_date"]
        )
