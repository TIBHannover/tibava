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
from pympi.Elan import Eaf, to_eaf
from tibava_data import Annotation as Data_Annotation
from tibava_data import DataManager, Shot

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


@ExporterManager.export_parser("elan")
class ELANExporterParser(Parser):
    def __init__(self):

        self.valid_parameter = {
            "shot_timeline_id": {"default": None},
            "aggregation": {"parser": int, "default": 0},
        }

        print(f"ELANExporterParser {dir(self)}", flush=True)


@ExporterManager.export_plugin("elan")
class ELANExporter(Exporter):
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
        eaf = Eaf(author="")
        eaf.remove_tier("default")
        eaf.add_linked_file(file_path=f"{video.id.hex}.mp4", mimetype="video/mp4")

        # get the boundary information from the timeline selected in parameters
        try:
            shot_timeline_db = Timeline.objects.get(
                id=parameters.get("shot_timeline_id")
            )
        except Timeline.DoesNotExist:
            raise Exception

        aggregation = ["max", "min", "mean"][parameters.get("aggregation")]

        # if the timeline is not of type annotation, raise an Exception
        if shot_timeline_db.type != Timeline.TYPE_ANNOTATION:
            raise Exception

        # get the shots from the boundary timeline
        shots = []
        shot_timeline_segments = TimelineSegment.objects.filter(
            timeline=shot_timeline_db
        )
        for x in shot_timeline_segments:
            shots.append(Shot(start=x.start, end=x.end))

        data_manager = DataManager("/predictions/")

        # for all timelines
        for timeline_db in Timeline.objects.filter(video=video):
            tier = timeline_db.name

            # ignore timelines with the same name TODO: check if there is a better way
            if tier in list(eaf.tiers.keys()):
                continue
            eaf.add_tier(tier_id=tier)
            # store all annotations

            tl_type = timeline_db.plugin_run_result

            # if the type of the timeline is scalar convert it to elan format
            if tl_type is not None:
                # if it is not of type SCALAR, skip it
                if tl_type.type != PluginRunResult.TYPE_SCALAR:
                    continue

                scalar_data = data_manager.load(timeline_db.plugin_run_result.data_id)
                with scalar_data:
                    y = np.asarray(scalar_data.y)
                    time = np.asarray(scalar_data.time)
                    for i, shot in enumerate(shots):
                        annotations = []
                        shot_y_data = y[
                            np.logical_and(time >= shot.start, time <= shot.end)
                        ]
                        # print(f"{shot.start} - {shot.end}")

                        if len(shot_y_data) <= 0:
                            continue

                        y_agg = 0

                        if aggregation == "mean":
                            y_agg = np.mean(shot_y_data)
                        if aggregation == "max":
                            y_agg = np.max(shot_y_data)
                        if aggregation == "min":
                            y_agg = np.min(shot_y_data)

                        start_time = int(shot.start * 1000)
                        end_time = int(shot.end * 1000)
                        anno = str(round(float(y_agg), 3))

                        annotations.append(f"value:{anno}")
                        if len(annotations) > 0:
                            eaf.add_annotation(
                                tier,
                                start=start_time,
                                end=end_time,
                                value=", ".join(annotations),
                            )
            # if it is an annotation timeline already, just export it
            else:
                for id, segment_db in enumerate(timeline_db.timelinesegment_set.all()):
                    start_time = int(segment_db.start * 1000)
                    end_time = int(segment_db.end * 1000)
                    # print(f"{start_time} - {end_time}")
                    # TODO: check why this occurs
                    if start_time <= end_time:
                        continue
                    annotations = []
                    # if the timeline contains annotations, export them
                    if len(segment_db.timelinesegmentannotation_set.all()) > 0:
                        annotations = []
                        for (
                            segment_annotation_db
                        ) in segment_db.timelinesegmentannotation_set.all():
                            category = segment_annotation_db.annotation.category
                            name = segment_annotation_db.annotation.name
                            if category is not None:
                                anno = f"{category.name}:{name}"
                            else:
                                anno = f"{name}"
                            annotations.append(anno)
                        if len(annotations) > 0:
                            eaf.add_annotation(
                                tier,
                                start=start_time,
                                end=end_time,
                                value="; ".join(annotations),
                            )
                    else:
                        # if it does not contain annotations, export the boundaries with placeholder values (here: shot number)
                        eaf.add_annotation(
                            tier, start=start_time, end=end_time, value=f"value:{id}"
                        )

        name = f"{video.id.hex[:6]}_{uuid.uuid4().hex[:6]}.eaf"
        file = uuid.uuid4()
        output_path = self.config.get("output_path") / f"{file.hex}.eaf"
        to_eaf(file_path=output_path, eaf_obj=eaf)

        return ExporterResult(name=name, file=file, format="eaf")
