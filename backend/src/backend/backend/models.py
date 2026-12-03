import logging
import os
import shutil
import uuid
from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.db import models
from django.db.models.signals import post_delete
from django.dispatch import receiver

from backend.utils import media_dir_to_file, media_path_to_file
from backend.utils.upload import VIDEO_EXTENSIONS
from backend.utils.color import rgb_to_hex, random_rgb
from data import DataManager
from .managers import SportVidUserManager


logger = logging.getLogger(__name__)


def random_color_string():
    return rgb_to_hex(random_rgb())


def default_homography_matrix():
    return [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]]


def receiver_with_multiple_senders(signal, senders, **kwargs):
    def decorator(receiver_func):
        for sender in senders:
            if isinstance(signal, (list, tuple)):
                for s in signal:
                    s.connect(receiver_func, sender=sender, **kwargs)
            else:
                signal.connect(receiver_func, sender=sender, **kwargs)
        return receiver_func
    return decorator


class SportVidUser(AbstractUser):
    role=models.CharField(max_length=256, default="user")
    max_storage_size = models.BigIntegerField(default=100 * 1024 * 1024 * 1024) # GB
    used_storage_size = models.BigIntegerField(default=0)
    max_video_size = models.BigIntegerField(default=5 * 1024 * 1024 * 1024)  # GB, 500MB: 500*1024*1024
    max_file_size = models.BigIntegerField(default=5 * 1024 * 1024 * 1024)  # GB
    dashboard_layout = models.JSONField(default=dict, blank=True)
    video_view_mode = models.CharField(max_length=16, default="grid", blank=True)
    # "simple" | "complex" -- controls how many parameters ModalPluginRun.vue exposes per
    # plugin (see usePluginParams.js). Defaults to "complex" so nothing changes for accounts
    # that predate this field; chosen explicitly at registration or switched later in settings.
    experience_mode = models.CharField(max_length=16, default="complex", blank=True)
    objects = SportVidUserManager()

    def to_dict(self, include_refs_hashes=True, include_refs=False, **kwargs):
        return {
            "id": self.id,
            "username": self.username,
            "email": self.email,
            "role": self.role,
            "max_storage_size": self.max_storage_size,
            "used_storage_size": self.used_storage_size,
            "max_video_size": self.max_video_size,
            "max_file_size": self.max_file_size,
            "date_joined": self.date_joined,
            "dashboard_layout": self.dashboard_layout,
            "video_view_mode": self.video_view_mode,
            "experience_mode": self.experience_mode,
            "is_active": self.is_active,
        }

    def __str__(self):
        return self.username


class Video(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, blank=True, null=True, on_delete=models.CASCADE
    )
    name = models.CharField(max_length=256)
    file = models.UUIDField(default=uuid.uuid4,blank=True, null=True)
    file_size = models.BigIntegerField(default=0)
    ext = models.CharField(max_length=256)
    # status field for processing/done/error
    STATUS_PROCESSING = "P"
    STATUS_DONE = "D"
    STATUS_ERROR = "E"
    STATUS = {
        STATUS_PROCESSING: "PROCESSING",
        STATUS_DONE: "DONE",
        STATUS_ERROR: "ERROR",
    }
    status = models.CharField(
        max_length=2,
        choices=[(k, v) for k, v in STATUS.items()],
        default=STATUS_DONE,
    )
    # progress status for HLS conversion
    progress = models.FloatField(default=0.0)
    # smoothed estimate (seconds) of the conversion time still remaining; null while
    # nothing has been reported yet or once the video is no longer being converted.
    eta_seconds = models.FloatField(blank=True, null=True)
    date = models.DateTimeField(auto_now_add=True)
    # some extracted meta information
    fps = models.FloatField(blank=True, null=True)
    duration = models.FloatField(blank=True, null=True)
    height = models.IntegerField(blank=True, null=True)
    width = models.IntegerField(blank=True, null=True)

    field_length = models.FloatField(blank=True, null=True)
    field_width = models.FloatField(blank=True, null=True)
    division = models.CharField(max_length=1024, blank=True, null=True)
    current_position = models.IntegerField(blank=True, null=True)
    total_number_of_teams = models.IntegerField(blank=True, null=True)
    age_group = models.CharField(max_length=1024, blank=True, null=True)
    sport = models.CharField(max_length=1024, blank=True, null=True)
    task_id = models.CharField(max_length=256, blank=True, null=True)
    asset_dir = models.CharField(max_length=1024, blank=True, null=True)
    manifest_path = models.CharField(max_length=1024, blank=True, null=True)
    media_path = models.CharField(max_length=1024, blank=True, null=True)
    # camera motion category, set by the camera_motion_classification plugin
    CAMERA_MOTION_STATIC = "static"
    CAMERA_MOTION_PAN = "pan"
    CAMERA_MOTION_ZOOM = "zoom"
    CAMERA_MOTION_PAN_ZOOM = "pan_zoom"
    CAMERA_MOTION_UNKNOWN = "unknown"
    CAMERA_MOTION = {
        CAMERA_MOTION_STATIC: "STATIC",
        CAMERA_MOTION_PAN: "PAN",
        CAMERA_MOTION_ZOOM: "ZOOM",
        CAMERA_MOTION_PAN_ZOOM: "PAN_ZOOM",
        CAMERA_MOTION_UNKNOWN: "UNKNOWN",
    }
    camera_motion = models.CharField(
        max_length=16,
        choices=[(k, v) for k, v in CAMERA_MOTION.items()],
        blank=True,
        null=True,
    )
    lens_profile = models.ForeignKey(
        "LensProfile", blank=True, null=True, on_delete=models.SET_NULL, related_name="videos"
    )
    # EIS crop of the recording mode (zoom about the frame centre, f / crop), see utils/lens.py:recording_modes
    lens_crop = models.FloatField(default=1.0)

    def to_dict(self, include_refs_hashes=True, include_refs=False, **kwargs):
        return {
            "name": self.name,
            "file": self.file.hex,
            "id": self.id.hex,
            "ext": self.ext,
            "asset_dir": self.asset_dir,
            "manifest_path": self.manifest_path,
            "media_path": self.media_path,
            "date": self.date,
            "fps": self.fps,
            "duration": self.duration,
            "height": self.height,
            "width": self.width,
            "num_timelines": len(Timeline.objects.filter(video=self)),
            "has_tracking_data": TrackingData.objects.filter(video=self).exists(),
            "field_length": self.field_length,
            "field_width": self.field_width,
            "division": self.division,
            "current_position": self.current_position,
            "total_number_of_teams": self.total_number_of_teams,
            "age_group": self.age_group,
            "sport": self.sport,
            "camera_motion": self.camera_motion,
            "lens_profile_id": self.lens_profile_id.hex if self.lens_profile_id else None,
            "lens_crop": self.lens_crop,
            "status": self.status,
            "progress": self.progress,
            "eta_seconds": self.eta_seconds,
            "processing": True if self.status == self.STATUS_PROCESSING else False,
        }

    def clone(self, owner=None, include_timelines=True, include_annotations=True):
        video_dict = self.to_dict(include_refs_hashes=False, include_refs=False)
        del video_dict["id"]
        if owner is not None:
            video_dict["owner"] = owner

        new_video_db = Video.objects.create(**video_dict)
        if include_timelines:
            for timeline in Timeline.objects.filter(video=self):
                timeline.clone(
                    video=new_video_db, include_annotations=include_annotations
                )
        return new_video_db


class TrackingData(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, blank=True, null=True, on_delete=models.CASCADE
    )
    video = models.ForeignKey(Video, blank=True, null=True, on_delete=models.CASCADE)
    name = models.CharField(max_length=256)
    file = models.UUIDField(default=uuid.uuid4,blank=True, null=True)
    file_size = models.BigIntegerField(default=0)
    meta_file = models.UUIDField(blank=True, null=True)
    meta_file_size = models.BigIntegerField(default=0)
    ext = models.CharField(default="", max_length=256)
    meta_ext = models.CharField(default="", max_length=256)
    date = models.DateTimeField(auto_now_add=True)
    file_type = models.CharField(default="", max_length=256)
    delimiter = models.CharField(default=";", max_length=10)

    def to_dict(self, include_refs_hashes=True, include_refs=False, **kwargs):
        result = {
            "name": self.name,
            "file": self.file.hex,
            "meta_file": self.meta_file.hex if self.meta_file else None,
            "id": self.id.hex,
            "ext": self.ext,
            "meta_ext": self.meta_ext,
            "date": self.date,
            "file_type": self.file_type,
            "delimiter": self.delimiter,
        }
        if include_refs_hashes:
            result["video_id"] = self.video.id.hex
        return result


@receiver_with_multiple_senders(signal=post_delete, senders=[Video,TrackingData])
def delete_file(sender, instance, **kwargs):
    """Remove the files of a deleted video or tracking data upload, for every delete path (cascades, admin, shell),
    including a video's archive and HLS folder."""
    id_hex = instance.id.hex
    logger.info("Deleting file(s) of %s %s", sender.__name__, id_hex)
    extensions = {instance.ext}
    if sender == Video:
        # the upload (original extension) and what the conversion made of it
        extensions |= {*VIDEO_EXTENSIONS, ".tar.gz", ".tar.gz.partial"}
    for ext in extensions:
        if not ext:
            continue  # an empty extension would address the HLS folder, not a file
        path = media_path_to_file(id_hex, ext)
        if os.path.isfile(path):
            os.remove(path)
            logger.info("Removed file %s", path)
    if sender == Video:
        shutil.rmtree(os.path.join(media_dir_to_file(id_hex), id_hex), ignore_errors=True)
    if sender == TrackingData:
        if instance.meta_file:
            meta_path = media_path_to_file(instance.meta_file.hex, instance.meta_ext)
            if os.path.isfile(meta_path):
                os.remove(meta_path)
                logger.info("Removed file %s", meta_path)


class Plugin(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)

    def to_dict(self, include_refs_hashes=True, include_refs=False, **kwargs):
        result = {"id": self.id.hex}
        return result


class PluginRun(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    video = models.ForeignKey(Video, on_delete=models.CASCADE)
    
    # source data for plugin runs to delete data when plugin run is deleted (and vice versa for specific cases)
    tracking_data = models.ForeignKey(
        TrackingData,
        blank=True,
        null=True,
        on_delete=models.CASCADE,
        related_name="plugin_runs",
    )
    calibration_asset = models.ForeignKey(
        "CalibrationAssets",
        blank=True,
        null=True,
        on_delete=models.CASCADE,
        related_name="plugin_runs",
    )
    source_plugin_run = models.ForeignKey(
        "self",
        blank=True,
        null=True,
        on_delete=models.CASCADE,
        related_name="derived_plugin_runs",
    )
    
    date = models.DateTimeField(auto_now_add=True)
    # auto_now so it actually moves on every .save(); the queryset-update progress path
    # in analyser_client.py sets it explicitly since auto_now doesn't fire there.
    update_date = models.DateTimeField(auto_now=True)
    type = models.CharField(max_length=256)
    progress = models.FloatField(default=0.0)
    # smoothed estimate (seconds) of the run's remaining time; null until the analyser
    # reports enough to extrapolate, and reset to null on QUEUED / DONE / ERROR.
    eta_seconds = models.FloatField(blank=True, null=True)
    in_scheduler = models.BooleanField(default=False)
    # how often the run was started again after a worker restart interrupted it (backend/plugin_runs.py)
    restart_count = models.PositiveSmallIntegerField(default=0)
    # ML provenance: the validated parameters the run was started
    # with (incl. checkpoint and thresholds) and the Ray plugins with their versions that
    # produced the results. Empty for runs from before migration 0065.
    parameters = models.JSONField(blank=True, null=True)
    provenance = models.JSONField(blank=True, null=True)
    # The parameters as submitted, before validation; a re-queued run is validated from these. Null for runs with
    # uploaded files (they can't be started again) and runs from before migration 0072.
    request_parameters = models.JSONField(blank=True, null=True)
    # why the run ended in ERROR: {"type": "<snake_case>", "message": ..., "details": {...}}
    # (backend.utils.task.TaskFailure); {"type": "internal_error"} for unexpected errors
    failure_reason = models.JSONField(blank=True, null=True)
    # What a successful run actually did, when that is more than its type says (docs/components/backend/plugin-runs.md, Run outcome).
    outcome = models.JSONField(blank=True, null=True)
    task_id = models.CharField(max_length=256, blank=True, null=True) # associate PluginRun DB entry with Celery run_plugin task.
    
    STATUS_UNKNOWN = "U"
    STATUS_ERROR = "E"
    STATUS_DONE = "D"
    STATUS_RUNNING = "R"
    STATUS_QUEUED = "Q"
    STATUS_WAITING = "W"
    STATUS = {
        STATUS_UNKNOWN: "UNKNOWN",
        STATUS_ERROR: "ERROR",
        STATUS_DONE: "DONE",
        STATUS_RUNNING: "RUNNING",
        STATUS_QUEUED: "QUEUED",
        STATUS_WAITING: "WAITING",
    }
    status = models.CharField(
        max_length=2,
        choices=[(k, v) for k, v in STATUS.items()],
        default=STATUS_UNKNOWN,
    )

    def to_dict(self, include_refs_hashes=True, include_refs=False, **kwargs):
        result = {
            "id": self.id.hex,
            "type": self.type,
            "date": self.date,
            "update_date": self.update_date,
            "progress": self.progress,
            "eta_seconds": self.eta_seconds,
            "status": self.STATUS[self.status],
            "parameters": self.parameters,
            "provenance": self.provenance,
            "failure_reason": self.failure_reason,
            "outcome": self.outcome,
            "restart_count": self.restart_count,
        }
        if include_refs_hashes:
            result["video_id"] = self.video.id.hex
        return result


class PluginRunResult(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    plugin_run = models.ForeignKey(
        PluginRun, on_delete=models.CASCADE, related_name="results"
    )
    name = models.CharField(max_length=256)
    data_id = models.CharField(null=True, max_length=64)
    TYPE_VIDEO = "V"
    TYPE_IMAGES = "I"
    TYPE_SCALAR = "S"
    TYPE_LIST = "TL"
    TYPE_DICT = "TD"
    TYPE_HIST = "H"
    TYPE_SHOTS = "SH"
    TYPE_RGB_HIST = "R"
    TYPE_CLUSTER = "CL"
    TYPE_FACE = "FA"
    TYPE_IMAGE_EMBEDDINGS = "E"
    TYPE_BBOXES = "B"
    TYPE_POS = "P"
    TYPE_FL = "FL"
    TYPE_KPI = "KPI"
    TYPE_NDARRAY = "NPY"
    TYPE_REID_DATA = "RID"
    TYPE_TEAMS_DATA = "TID"
    TYPE = {
        TYPE_VIDEO: "VIDEO",
        TYPE_IMAGES: "IMAGES",
        TYPE_SCALAR: "SCALAR",
        TYPE_LIST: "LIST",
        TYPE_DICT: "DICT",
        TYPE_HIST: "HIST",
        TYPE_SHOTS: "SHOTS",
        TYPE_RGB_HIST: "RGB_HIST",
        TYPE_CLUSTER: "CLUSTER",
        TYPE_FACE: "FACE",
        TYPE_IMAGE_EMBEDDINGS: "IMAGE_EMBEDDINGS",
        TYPE_BBOXES: "BBOXES",
        TYPE_POS: "POS",
        TYPE_FL: "FL",
        TYPE_KPI: "KPI",
        TYPE_NDARRAY: "NPY",
        TYPE_REID_DATA: "RID",
        TYPE_TEAMS_DATA: "TID"
    }
    type = models.CharField(
        max_length=3,
        choices=[(k, v) for k, v in TYPE.items()],
        default=TYPE_SCALAR,
    )

    def to_dict(self, include_refs_hashes=True, include_refs=False, **kwargs):
        result = {
            "id": self.id.hex,
            "name": self.name,
            "type": self.TYPE[self.type],
            "data_id": self.data_id,
        }
        if include_refs_hashes:
            result["plugin_run_id"] = self.plugin_run.id.hex
        return result


@receiver(post_delete, sender=PluginRunResult)
def delete_pluginresult_data(sender, instance, **kwargs):
    logger.info(
        f"Deleting PluginRunResult {instance.id} from user {instance.plugin_run.video.owner.username}"
    )
    data_manager = DataManager("/predictions/")
    # --- images
    if instance.type == PluginRunResult.TYPE_IMAGES:
        data = data_manager.load(instance.data_id)
        try:
            with data:
                data.load()
            images = data.images
        except AttributeError:
            images = []
        for image in images:
            path = data_manager._create_file_path(image.id, image.ext)
            if os.path.exists(path):
                os.remove(path)
    # --- cluster items
    for clusteritem in instance.cluster_items.all():
        filename, ext = clusteritem.image_path.split("/")[-1].split(".")

        path = data_manager._create_file_path(filename, ext)
        if os.path.exists(path):
            os.remove(path)
    # --- delete from physical storage
    data_manager.delete(instance.data_id)
    

class Timeline(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    video = models.ForeignKey(Video, on_delete=models.CASCADE)
    plugin_run_result = models.ForeignKey(
        PluginRunResult, on_delete=models.CASCADE, null=True, blank=True
    )
    name = models.CharField(max_length=256)

    TYPE_ANNOTATION = "A"
    TYPE_PLUGIN_RESULT = "R"
    TYPE_TRANSCRIPT = "T"
    TYPE = {
        TYPE_ANNOTATION: "ANNOTATION",
        TYPE_PLUGIN_RESULT: "PLUGIN_RESULT",
        TYPE_TRANSCRIPT: "TRANSCRIPT",
    }
    type = models.CharField(
        max_length=2,
        choices=[(k, v) for k, v in TYPE.items()],
        default=TYPE_ANNOTATION,
    )
    order = models.IntegerField(default=-1)
    parent = models.ForeignKey("self", on_delete=models.CASCADE, null=True, blank=True)
    collapse = models.BooleanField(default=False)

    VISUALIZATION_COLOR = "C"
    VISUALIZATION_CATEGORY_COLOR = "CC"
    VISUALIZATION_SCALAR_COLOR = "SC"
    VISUALIZATION_SCALAR_LINE = "SL"
    VISUALIZATION_HIST = "H"
    VISUALIZATION = {
        VISUALIZATION_COLOR: "COLOR",
        VISUALIZATION_CATEGORY_COLOR: "CATEGORY_COLOR",
        VISUALIZATION_SCALAR_COLOR: "SCALAR_COLOR",
        VISUALIZATION_SCALAR_LINE: "SCALAR_LINE",
        VISUALIZATION_HIST: "HIST",
    }
    visualization = models.CharField(
        max_length=2,
        choices=[(k, v) for k, v in VISUALIZATION.items()],
        default=VISUALIZATION_COLOR,
    )
    colormap = models.CharField(max_length=256, null=True, blank=True)
    colormap_inverse = models.BooleanField(default=False)

    def save(self, *args, **kwargs):
        if self.order < 0:
            self.order = Timeline.objects.filter(video=self.video).count()
        super(Timeline, self).save(*args, **kwargs)

    class Meta: ordering = ["order"]

    def to_dict(self, include_refs_hashes=True, include_refs=False, **kwargs):
        result = {
            "id": self.id.hex,
            "video_id": self.video.id.hex,
            "name": self.name,
            "type": self.TYPE[self.type],
            "visualization": self.VISUALIZATION[self.visualization],
            "order": self.order,
            "collapse": self.collapse,
            "colormap": self.colormap,
            "colormap_inverse": self.colormap_inverse,
        }

        if self.parent:
            result["parent_id"] = self.parent.id.hex
        else:
            result["parent_id"] = None

        if include_refs_hashes:
            result["timeline_segment_ids"] = [
                x.id.hex for x in self.timelinesegment_set.all()
            ]
            if self.plugin_run_result:
                result["plugin_run_result_id"] = self.plugin_run_result.id.hex

        elif include_refs:
            result["timeline_segments"] = [
                x.to_dict(
                    include_refs_hashes=include_refs_hashes,
                    include_refs=include_refs,
                    **kwargs,
                )
                for x in self.timelinesegment_set.all()
            ]
        return result

    def clone(self, video=None, include_annotations=True):
        if not video: video = self.video
        
        new_timeline_db = Timeline.objects.create(
            video=video, name=self.name, type=self.type
        )
        timeline_segment_added = []
        timeline_segment_annotations_added = []
        
        for segment in self.timelinesegment_set.all():
            result = segment.clone(new_timeline_db, include_annotations)
            timeline_segment_added.extend(result["timeline_segment_added"])
            timeline_segment_annotations_added.extend(
                result["timeline_segment_annotation_added"]
            )
        return {
            "timeline_added": new_timeline_db,
            "timeline_segment_added": timeline_segment_added,
            "timeline_segment_annotation_added": timeline_segment_annotations_added,
        }


class AnnotationCategory(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    video = models.ForeignKey(Video, blank=True, null=True, on_delete=models.CASCADE)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, blank=True, null=True, on_delete=models.CASCADE
    )
    name = models.CharField(max_length=256)
    color = models.CharField(max_length=256, default=random_color_string)

    def to_dict(self, **kwargs):
        result = {
            "id": self.id.hex,
            "name": self.name,
            "color": self.color,
        }
        return result


class Annotation(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    category = models.ForeignKey(
        AnnotationCategory, on_delete=models.CASCADE, null=True
    )
    video = models.ForeignKey(Video, blank=True, null=True, on_delete=models.CASCADE)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, blank=True, null=True, on_delete=models.CASCADE
    )
    name = models.CharField(max_length=1024)
    color = models.CharField(max_length=256, default=random_color_string)

    def to_dict(self, include_refs_hashes=True, include_refs=False, **kwargs):
        result = {
            "id": self.id.hex,
            "name": self.name,
            "color": self.color,
        }
        if include_refs_hashes and self.category:
            result["category_id"] = self.category.id.hex
        elif include_refs and self.category:
            result["category"] = self.category.to_dict(
                include_refs_hashes=True, include_refs=False, **kwargs
            )
        return result


class TimelineSegment(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    timeline = models.ForeignKey(Timeline, on_delete=models.CASCADE)
    annotations = models.ManyToManyField(
        Annotation, through="TimelineSegmentAnnotation"
    )
    color = models.CharField(max_length=256, null=True)
    start = models.FloatField(default=0)
    end = models.FloatField(default=0)

    class Meta: ordering = ["start"]

    def to_dict(self, include_refs_hashes=True, include_refs=False, **kwargs):
        result = {
            "id": self.id.hex,
            "timeline_id": self.timeline.id.hex,
            "color": self.color,
            "start": self.start,
            "end": self.end,
        }
        if include_refs_hashes:
            result["annotation_ids"] = [x.id.hex for x in self.annotations.all()]
        if include_refs:
            result["annotations"] = [
                x.to_dict(include_refs_hashes=True, include_refs=False, **kwargs)
                for x in self.annotations.all()
            ]
        return result

    def clone(self, timeline=None, include_annotations=True):
        if not timeline:
            timeline = self.timeline
        new_timeline_segment_db = TimelineSegment.objects.create(
            timeline=timeline, color=self.color, start=self.start, end=self.end
        )
        if not include_annotations: return new_timeline_segment_db

        timeline_segment_annotation_added = []
        for annotation in self.timelinesegmentannotation_set.all():
            timeline_segment_annotation_added.extend(
                annotation.clone(new_timeline_segment_db)[
                    "timeline_segment_annotation_added"
                ]
            )
        return {
            "timeline_segment_added": [new_timeline_segment_db],
            "timeline_segment_annotation_added": timeline_segment_annotation_added,
        }


class TimelineSegmentAnnotation(models.Model):  # many-to-many connection
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    timeline_segment = models.ForeignKey(TimelineSegment, on_delete=models.CASCADE)
    annotation = models.ForeignKey(Annotation, on_delete=models.CASCADE)
    date = models.DateTimeField(auto_now_add=True)

    def to_dict(self, include_refs_hashes=True, **kwargs):
        result = {
            "id": self.id.hex,
            "date": self.date,
        }
        if include_refs_hashes:
            result["annotation_id"] = self.annotation.id.hex
            result["timeline_segment_id"] = self.timeline_segment.id.hex
        return result

    def clone(self, timeline_segment):
        new_timeline_segment_annotation_db = TimelineSegmentAnnotation.objects.create(
            timeline_segment=timeline_segment,
            annotation=self.annotation,
        )
        return {
            "timeline_segment_annotation_added": [new_timeline_segment_annotation_db]
        }


class Shortcut(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    video = models.ForeignKey(Video, blank=True, null=True, on_delete=models.CASCADE)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, blank=True, null=True, on_delete=models.CASCADE
    )
    type = models.CharField(max_length=256, null=True)
    keys = models.JSONField(null=True)
    keys_string = models.CharField(max_length=256, null=True)
    date = models.DateTimeField(auto_now_add=True)

    def to_dict(self, include_refs_hashes=True, **kwargs):
        result = {
            "id": self.id.hex,
            "date": self.date,
            "type": self.type,
            "keys": self.keys,
        }
        if include_refs_hashes:
            result["video_id"] = self.video.id.hex if self.video else None
        return result

    @classmethod
    def generate_keys_string(cls, keys):
        keys = set([x.lower() for x in keys])
        keys_string = []
        if "ctrl" in keys:
            keys_string.append("ctrl")
            keys.remove("ctrl")
        if "shift" in keys:
            keys_string.append("shift")
            keys.remove("shift")
        for key in keys:
            keys_string.append(key)
        return "+".join(keys_string)


class AnnotationShortcut(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    shortcut = models.ForeignKey(Shortcut, on_delete=models.CASCADE)
    annotation = models.ForeignKey(Annotation, on_delete=models.CASCADE)
    date = models.DateTimeField(auto_now_add=True)

    def to_dict(self, include_refs_hashes=True, **kwargs):
        result = {
            "id": self.id.hex,
            "date": self.date,
        }
        if include_refs_hashes:
            result["shortcut_id"] = self.shortcut.id.hex
            result["annotation_id"] = self.annotation.id.hex
        return result


class ClusterTimelineItem(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    plugin_run = models.ForeignKey(PluginRun, default=None, on_delete=models.CASCADE)
    video = models.ForeignKey(Video, blank=True, null=True, on_delete=models.CASCADE)
    cluster_id = models.UUIDField(null=True, blank=True)
    name = models.CharField(max_length=256)

    TYPE_FACE = "A"
    TYPE_PLACE = "P"
    TYPE = {
        TYPE_FACE: "FACE",
        TYPE_PLACE: "PLACE",
    }
    type = models.CharField(
        max_length=2,
        choices=[(k, v) for k, v in TYPE.items()],
        default=TYPE_FACE,
    )

    def to_dict(self, include_refs_hashes=True, include_refs=False, **kwargs):
        result = {
            "id": self.id.hex,
            "name": self.name,
            "cluster_id": self.cluster_id.hex,
            "plugin_run": self.plugin_run.id.hex,
            "type": self.type,
            "items": [item.to_dict() for item in self.items.all()],
        }

        if self.video:
            result["video"] = self.video.id.hex
        return result


class ClusterItem(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    cluster_timeline_item = models.ForeignKey(
        ClusterTimelineItem, on_delete=models.CASCADE, related_name="items"
    )
    video = models.ForeignKey(Video, null=True, on_delete=models.CASCADE)
    embedding_id = models.CharField(max_length=100)
    image_path = models.CharField(max_length=128, null=True)
    plugin_run_result = models.ForeignKey(
        PluginRunResult, on_delete=models.CASCADE, related_name="cluster_items"
    )
    time = models.FloatField()
    delta_time = models.FloatField()
    is_sample = models.BooleanField(default=False)

    TYPE_FACE = "A"
    TYPE_PLACE = "P"
    TYPE = {
        TYPE_FACE: "FACE",
        TYPE_PLACE: "PLACE",
    }
    type = models.CharField(
        max_length=2,
        choices=[(k, v) for k, v in TYPE.items()],
        default=TYPE_FACE,
    )

    def to_dict(self):
        result = {
            "id": self.id.hex,
            "image_path": self.image_path,
            "type": self.TYPE[self.type],
            "time": self.time,
            "delta_time": self.delta_time,
            "is_sample": self.is_sample,
        }
        return result


class VideoAnalysisState(models.Model):
    video = models.OneToOneField(
        Video,
        on_delete=models.CASCADE,
        primary_key=True,
    )
    selected_shots = models.ForeignKey(
        Timeline,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
    )
    selected_place_clustering = models.ForeignKey(
        PluginRun,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="video_analyses_state_place_clustering",
    )
    selected_face_clustering = models.ForeignKey(
        PluginRun,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="video_analyses_state_face_clustering",
    )

    def to_dict(self):
        result = {
            "selected_shots": (
                self.selected_shots.id.hex if self.selected_shots else None
            ),
            "selected_place_clustering": (
                self.selected_place_clustering.id.hex
                if self.selected_place_clustering
                else None
            ),
            "selected_face_clustering": (
                self.selected_face_clustering.id.hex
                if self.selected_face_clustering
                else None
            ),
        }
        return result


class CalibrationAssets(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    video = models.ForeignKey(Video, blank=True, null=True, on_delete=models.CASCADE)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, blank=True, null=True, on_delete=models.CASCADE
    )
    name = models.CharField(max_length=1024)
    sport = models.CharField(max_length=1024, null=True)
    # store 3x3 matrix as JSON array of arrays, default to identity matrix
    homography_matrix = models.JSONField(default=default_homography_matrix)
    object_type = models.CharField(max_length=1024, null=True)
    # intrinsics (scaled to the video) the point correspondences were undistorted with before
    # the homography fit; null means the homography works on raw (distorted) video coordinates
    lens_intrinsics = models.JSONField(blank=True, null=True)
    # camera position/orientation recovered from the homography and lens_intrinsics
    camera_pose = models.JSONField(blank=True, null=True)
    # RMS error (metres on the pitch) of the point correspondences under the homography; these
    # are the points it was fitted on, so it is a lower bound (always 0 with exactly 4 points)
    reprojection_error = models.FloatField(blank=True, null=True)
    # The Calibration the four fields above mirror, i.e. the active one that everything downstream uses.
    active_calibration = models.ForeignKey(
        "Calibration",
        blank=True,
        null=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )

    def apply_calibration(self, calibration):
        """Make one of this asset's calibrations the active one and mirror it onto the asset, where every
        consumer reads it from. Saves the asset."""
        self.active_calibration = calibration
        self.homography_matrix = calibration.homography_matrix
        self.lens_intrinsics = calibration.lens_intrinsics
        self.camera_pose = calibration.camera_pose
        self.reprojection_error = calibration.reprojection_error
        self.save()

    def to_dict(self, include_refs_hashes=True, include_refs=True, **kwargs):
        result = {
            "id": self.id.hex,
            "name": self.name,
            "sport": self.sport,
            "homography_matrix": self.homography_matrix,
            "object_type": self.object_type,
            "lens_intrinsics": self.lens_intrinsics,
            "camera_pose": self.camera_pose,
            "reprojection_error": self.reprojection_error,
            "active_calibration_id": self.active_calibration_id.hex if self.active_calibration_id else None,
        }
        if include_refs:
            result["object_data"] = [x.to_dict() for x in self.object_data.all()]
            result["calibrations"] = [x.to_dict() for x in self.calibrations.all()]
        return result


class Calibration(models.Model):
    """One calibration of a CalibrationAssets, as computed by one plugin run; all are kept so the user can compare
    and pick (docs/components/backend/calibration.md, Calibrations)."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    calibration_asset = models.ForeignKey(
        CalibrationAssets, on_delete=models.CASCADE, related_name="calibrations"
    )
    # the run that computed it; deleting the run deletes its calibration with it
    plugin_run = models.ForeignKey(
        PluginRun, blank=True, null=True, on_delete=models.CASCADE, related_name="calibrations"
    )
    plugin = models.CharField(max_length=256, blank=True, default="")
    date = models.DateTimeField(auto_now_add=True)
    homography_matrix = models.JSONField(default=default_homography_matrix)
    lens_intrinsics = models.JSONField(blank=True, null=True)
    camera_pose = models.JSONField(blank=True, null=True)
    reprojection_error = models.FloatField(blank=True, null=True)
    # Why the homography was fitted on the raw clicks (no usable lens), shaped like PluginRun.failure_reason.
    # Shown to the user as a precision hint. Null with a lens.
    lens_notice = models.JSONField(blank=True, null=True)

    class Meta: ordering = ["-date"]

    def to_dict(self, **kwargs):
        # Without homography and lens snapshot: only the active calibration is applied (and mirrored onto the asset).
        lens = self.lens_intrinsics or {}
        return {
            "id": self.id.hex,
            "plugin": self.plugin,
            "plugin_run_id": self.plugin_run_id.hex if self.plugin_run_id else None,
            "date": self.date.isoformat(),
            "reprojection_error": self.reprojection_error,
            # "fisheye" for a lens profile (with its name), "angular" for one solved from the video,
            # null when the homography was fitted on the raw video coordinates
            "lens_model": lens.get("model"),
            "lens_profile_name": lens.get("lens_profile_name"),
            "lens_notice": self.lens_notice,
            "camera_pose": self.camera_pose,
        }


class PointCorrespondence(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False) # set editable to True?
    calibration_asset = models.ForeignKey(
        CalibrationAssets, 
        on_delete=models.CASCADE,
        related_name='object_data'
    )
    name = models.CharField(max_length=1024)
    active = models.BooleanField(default=False)
    comp_area_coords_rel = models.JSONField(default=list)
    video_coords_rel = models.JSONField(default=list)
    # The video time (ms) this object was clicked at; one row per (object, annotated frame). Null for unplaced rows
    # and older assets. See docs/components/backend/calibration.md (Annotated frames).
    time = models.FloatField(blank=True, null=True)

    def to_dict(self):
        return {
            "id": self.id.hex,
            "name": self.name,
            "active": self.active,
            "compAreaCoordsRel": self.comp_area_coords_rel,
            "videoCoordsRel": self.video_coords_rel,
            "time": self.time,
        }


class LensProfile(models.Model):
    """A lens profile imported from Gyroflow's lens profile database (OpenCV fisheye model)."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    # path of the profile inside the lens_profiles repository, stable across re-imports
    key = models.CharField(max_length=512, unique=True)
    name = models.CharField(max_length=512)
    group = models.CharField(max_length=128)
    brand = models.CharField(max_length=128, db_index=True)
    model = models.CharField(max_length=256, db_index=True)
    lens_model = models.CharField(max_length=256, blank=True, default="")
    camera_setting = models.CharField(max_length=256, blank=True, default="")
    note = models.CharField(max_length=1024, blank=True, default="")
    calib_width = models.IntegerField()
    calib_height = models.IntegerField()
    fps = models.FloatField(blank=True, null=True)
    camera_matrix = models.JSONField()
    distortion_coeffs = models.JSONField()
    rms_error = models.FloatField(blank=True, null=True)
    official = models.BooleanField(default=False)

    EIS_ON = "on"
    EIS_OFF = "off"
    EIS_UNKNOWN = "unknown"
    EIS = {
        EIS_ON: "ON",
        EIS_OFF: "OFF",
        EIS_UNKNOWN: "UNKNOWN",
    }
    # in-camera stabilization during calibration, parsed from the profile's free-text fields
    eis = models.CharField(
        max_length=8,
        choices=[(k, v) for k, v in EIS.items()],
        default=EIS_UNKNOWN,
    )
    # set when the profile needs more than the plain fisheye model (e.g. GoPro SuperView)
    unsupported_reason = models.CharField(max_length=256, blank=True, null=True)
    source_commit = models.CharField(max_length=64)
    raw = models.JSONField()

    class Meta: ordering = ["brand", "model", "lens_model", "calib_width"]

    def to_dict(self, **kwargs):
        return {
            "id": self.id.hex,
            "name": self.name,
            "group": self.group,
            "brand": self.brand,
            "model": self.model,
            "lens_model": self.lens_model,
            "camera_setting": self.camera_setting,
            "note": self.note,
            "calib_width": self.calib_width,
            "calib_height": self.calib_height,
            "fps": self.fps,
            "rms_error": self.rms_error,
            "official": self.official,
            "eis": self.eis,
            "supported": self.unsupported_reason is None,
            "unsupported_reason": self.unsupported_reason,
        }
