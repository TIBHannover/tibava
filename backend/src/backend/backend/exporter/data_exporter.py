import base64
import io
import json
import logging
import pathlib
import uuid
import zipfile
from typing import Dict

import numpy as np
import yaml
from django.conf import settings
from tibava_data import Annotation as Data_Annotation
from tibava_data import DataManager

from backend.exporter_manager import Exporter, ExporterManager, ExporterResult
from backend.models import (
    Annotation,
    ExporterRun,
    PluginRun,
    PluginRunResult,
    Timeline,
    TimelineSegment,
    Video,
)
from backend.utils import media_path_to_video
from backend.utils.parser import Parser


@ExporterManager.export_parser("data")
class DATAExporterParser(Parser):
    def __init__(self):

        self.valid_parameter = {
            "include_video": {"parser": bool, "default": True},
        }

        print(f"DATAExporterParser {dir(self)}", flush=True)


@ExporterManager.export_plugin("data")
class DATAExporter(Exporter):
    def __init__(self):
        super().__init__()

        self.config = {
            "output_path": pathlib.Path("/exports/"),
            "analyser_host": settings.GRPC_HOST,
            "analyser_port": settings.GRPC_PORT,
        }

    def __call__(
        self,
        parameters: Dict,
        video: Video,
        exporter_run: ExporterRun,
        **kwargs,
    ):
        include_category = parameters.get("include_category", True)
        include_video = parameters.get("include_video", True)

        name = f"{video.id.hex[:6]}_{uuid.uuid4().hex[:6]}.zip"
        file = uuid.uuid4()
        output_path = self.config.get("output_path") / f"{file.hex}.zip"
        with open(output_path, "wb") as f:
            with zipfile.ZipFile(f, "w") as zip_file:
                data_manager = DataManager("/predictions/")

                data_ids = set()
                for plugin_run_result_db in PluginRunResult.objects.filter(
                    plugin_run__video=video
                ):
                    try:
                        with open(
                            data_manager.data_path(plugin_run_result_db.data_id), "rb"
                        ) as f:
                            data_id = plugin_run_result_db.data_id
                            if data_id not in data_ids:
                                data_ids.add(data_id)
                                print(plugin_run_result_db.data_id, flush=True)
                                print(plugin_run_result_db.plugin_run, flush=True)
                                # Write the CSV data to the individual file
                                zip_file.writestr(
                                    f"data/{plugin_run_result_db.data_id}.zip", f.read()
                                )
                    except Exception as e:
                        print(
                            f"Could not load data from PluginRunResults: {plugin_run_result_db}"
                        )

                timelines = []

                print(len(Timeline.objects.filter(video=video)))
                for timeline_db in Timeline.objects.filter(video=video):
                    print(timeline_db.to_dict(), flush=True)
                    timelines.append(timeline_db.to_dict())
                    if timeline_db.type == Timeline.TYPE_ANNOTATION:
                        with data_manager.create_data(
                            "AnnotationData", timeline_db.id.hex
                        ) as data:
                            print("ANNOTATION", data.to_dict(), flush=True)
                            shot_timeline_segments = TimelineSegment.objects.filter(
                                timeline=timeline_db
                            )

                            for segment in shot_timeline_segments:
                                annotations = []

                                if len(segment.timelinesegmentannotation_set.all()) > 0:
                                    for (
                                        segment_annotation_db
                                    ) in segment.timelinesegmentannotation_set.all():
                                        if (
                                            include_category
                                            and segment_annotation_db.annotation.category
                                        ):
                                            annotations.append(
                                                segment_annotation_db.annotation.category.name
                                                + "::"
                                                + segment_annotation_db.annotation.name
                                            )
                                        else:
                                            annotations.append(
                                                segment_annotation_db.annotation.name
                                            )
                                data.annotations.append(
                                    Data_Annotation(
                                        start=segment.start,
                                        end=segment.end,
                                        labels=annotations,
                                    )
                                )

                        with open(data_manager.data_path(data.id), "rb") as f:
                            zip_file.writestr(f"data/{data.id}.zip", f.read())

                # Save all timelines
                zip_file.writestr(f"timelines.yml", yaml.safe_dump(timelines).encode())

                # Save all plugin_runs that are done
                plugin_runs = [
                    x.to_dict()
                    for x in PluginRun.objects.filter(video=video)
                    if x.status == PluginRun.STATUS_DONE
                ]
                zip_file.writestr(
                    f"plugin_runs.yml", yaml.safe_dump(plugin_runs).encode()
                )

                # Save all plugin_run_results
                plugin_run_results = [
                    x.to_dict()
                    for x in PluginRunResult.objects.filter(plugin_run__video=video)
                ]
                zip_file.writestr(
                    f"plugin_run_results.yml",
                    yaml.safe_dump(plugin_run_results).encode(),
                )

                # Save the video
                if include_video:
                    video_id_hex = video.id.hex if not video.file else video.file.hex
                    with open(media_path_to_video(video_id_hex, video.ext), "rb") as f:
                        zip_file.writestr(f"{video_id_hex}.{video.ext}", f.read())

                zip_file.writestr(
                    f"video.yml", yaml.safe_dump(video.to_dict()).encode()
                )

                meta = {"version": "1.0"}
                zip_file.writestr(f"meta.yml", yaml.safe_dump(meta).encode())

        return ExporterResult(name=name, file=file, format="zip")
