import os
import imageio
import json
import uuid
import logging
import tarfile

from pathlib import Path
from urllib.parse import urlparse

from django.views import View
from django.http import JsonResponse
from django.conf import settings

from celery.app.control import Control

from backend.utils.storage import add_used_storage, quota_exceeded_response, release_used_storage, would_exceed_quota
from backend.plugin_manager import PluginManager
from backend.utils import (
    download_file,
    media_url_to_file,
    media_dir_to_file,
    media_path_to_file
)
from backend.models import PluginRun, Video
from backend.permissions import can_read_all, readable, writable
from backend.log_context import log_event
from backend.utils.cancellation import active_plugin_runs, cancel_conversion, cancel_plugin_runs
from utils.helper import remove_file, remove_dir
from backend.tasks.convert_video import convert_video_to_hls
from backend.utils.api import ApiView


logger = logging.getLogger(__name__)


SPORT_FIELD_DEFAULTS = {
    "soccer":     (105.0, 68.0),
    "handball":   (40.0,  20.0),
    "basketball": (28.0,  15.0),
    "climbing":   (15.0,  15.0),
}


def parse_number(val):
    try:
        return float(val.replace(',', '.')) if val else None
    except ValueError:
        return None
            
                
class VideoUpload(ApiView):
    json_body = False  # multipart/form data

    legacy_errors = False  # already answered errors with error status codes

    def submit_analyse(self, plugins, **kwargs):
        plugin_manager = PluginManager()
        for plugin in plugins:
            plugin_manager(plugin, **kwargs)

    def post(self, request):
        try:
            video_id_uuid = uuid.uuid4()
            video_id = video_id_uuid.hex

            if "file" in request.FILES:
                if would_exceed_quota(request.user, request.FILES["file"].size):
                    return quota_exceeded_response()
                output_dir = media_dir_to_file(video_id)
                download_result = download_file(
                    output_dir=output_dir,
                    output_name=video_id,
                    file=request.FILES["file"],
                    max_size=request.user.max_video_size,
                    extensions=(".mkv", ".mp4", ".ogv"),
                )

                if download_result["status"] != "ok":
                    logger.error("VideoUpload::failed")
                    return JsonResponse(download_result, status=500)

                ext = download_result["ext"]  # the extension the file was stored under

                sport = request.POST.get("sport", "")
                default_length, default_width = SPORT_FIELD_DEFAULTS.get(sport, (105.0, 68.0))

                field_length = parse_number(request.POST.get("fieldLength"))
                if not field_length: field_length = default_length

                field_width = parse_number(request.POST.get("fieldWidth"))
                if not field_width: field_width = default_width

                video_db = Video.objects.create(
                    name=request.POST.get("title"),
                    id=video_id_uuid,
                    file=video_id_uuid,
                    file_size=request.FILES["file"].size,
                    ext=ext,
                    owner=request.user,
                    field_length=field_length,
                    field_width=field_width,
                    division=request.POST.get("division"),
                    current_position=request.POST.get("currentPosition"),
                    total_number_of_teams=request.POST.get("totalNumberofTeams"),
                    age_group=request.POST.get("ageGroup"),
                    sport=request.POST.get("sport"),
                    status=Video.STATUS_PROCESSING,
                )
                
                # NOTE: schedule conversion & analysis asynchronously.
                analyzers = []
                try: analyzers = request.POST.get("analyser").split(",")
                except Exception: analyzers = []
                
                output_root = media_dir_to_file(video_db.id.hex)
                file_in = media_path_to_file(video_db.id.hex, ext)
                asset_dir = os.path.join(output_root, video_db.id.hex)
                manifest_path = os.path.join(asset_dir, f'stream.m3u8')
                os.makedirs(asset_dir, exist_ok=True)
                
                logger.debug(f'out={output_root}, asset_dir={asset_dir}, file_in={file_in}, manifest_path={manifest_path}')

                # plugin_manager = PluginManager()
                # try:
                #     result = plugin_manager(
                #         "hls_convert", 
                #         video=video_db, 
                #         user=video_db.owner, 
                #         parameters=[
                #             {"name": "fmp4", "value": True},
                #             {"name": "segment_time", "value": 5},
                #             {"name": "output_root", "value": output_root},
                #             {"name": "file_in", "value": file_in},
                #             {"name": "asset_dir", "value": asset_dir},
                #             {"name": "manifest_path", "value": manifest_path},
                #         ]
                #     )
                # except Exception:
                #     logger.exception(f"Failed to schedule plugin 'hls_convert'")
                
                # NOTE: add comma-separated plugin names to run automatically on video upload.
                # plugins = []
                # if analyzers:
                #     plugins += analyzers
                # for plugin in plugins:
                #     try:
                #         plugin_manager(plugin, video=video_db, user=video_db.owner)
                #     except Exception:
                #         logger.exception(f"Failed to schedule plugin {plugin}")
                
                # Counted before the video can be seen: a delete right after the upload releases it again.
                add_used_storage(request.user, request.FILES["file"].size)

                task = convert_video_to_hls.apply_async((video_db.id.hex, ext, analyzers))
                video_db.task_id = task.id
                # .update(): if the video is already deleted again, save() would fail the upload
                Video.objects.filter(id=video_db.id).update(task_id=task.id)

                video_id_hex = video_db.id.hex if not video_db.file.hex else video_db.id.hex
                return JsonResponse(
                    {
                        "status": "ok",
                        "entries": [
                            {
                                "id": video_id,
                                **video_db.to_dict(),
                                "url": media_url_to_file(video_id_hex, video_db.ext),
                            }
                        ],
                    }
                )

            return JsonResponse({"status": "error", "type": "missing_values"}, status=500)  # no file

        except Exception:
            logger.exception("Video upload by user failed")
            return JsonResponse({"status": "error"}, status=500)


class VideoList(ApiView):
    legacy_errors = False  # already answered errors with error status codes

    def get(self, request):
        try:

            can_see_all = can_read_all(request.user, "Video")
            queryset = readable(Video, request.user)
            if can_see_all:
                queryset = queryset.select_related("owner")

            entries = []
            for video in queryset:
                d = video.to_dict()
                if can_see_all:
                    d["owner_username"] = video.owner.username if video.owner else None
                entries.append(d)
            return JsonResponse({"status": "ok", "entries": entries})
        except Exception as e:
            logger.exception("Error listing videos")
            return JsonResponse({"status": "error"}, status=500)


class VideoGet(ApiView):
    legacy_errors = False  # already answered errors with error status codes

    def get(self, request):
        try:

            can_see_all = can_read_all(request.user, "Video")
            qs = readable(Video, request.user).filter(id=request.GET.get("id"))
            if can_see_all:
                qs = qs.select_related("owner")
            entries = []
            for video in qs:
                video_id_hex = video.id.hex if not video.file else video.file.hex
                entry = {
                    **video.to_dict(),
                    "url": media_url_to_file(video_id_hex, video.ext),
                }
                if can_see_all:
                    entry["owner_username"] = video.owner.username if video.owner else None
                entries.append(entry)
            if len(entries) != 1:
                return JsonResponse({"status": "error", "type": "not_exist"}, status=500)
            return JsonResponse({"status": "ok", "entry": entries[0]})
        except Exception:
            logger.exception("Failed to get video")
            return JsonResponse({"status": "error"}, status=500)


class VideoRename(ApiView):
    legacy_errors = False  # already answered errors with error status codes

    def post(self, request):
        try:
            data = request.data

            if "id" not in data:
                return JsonResponse(
                    {"status": "error", "type": "missing_values"}, status=500
                )
            if "name" not in data:
                return JsonResponse(
                    {"status": "error", "type": "missing_values"}, status=500
                )
            if not isinstance(data.get("name"), str):
                return JsonResponse(
                    {"status": "error", "type": "wrong_request_body"}, status=500
                )

            try:
                video_db = writable(Video, request.user).get(id=data.get("id"))
            except Video.DoesNotExist:
                return JsonResponse(
                    {"status": "error", "type": "not_exist"}, status=500
                )

            video_db.name = data.get("name")
            video_db.save()
            return JsonResponse({"status": "ok", "entry": video_db.to_dict()})
        except Exception:
            logger.exception("Failed to rename video")
            return JsonResponse({"status": "error"}, status=500)


class VideoDelete(ApiView):
    legacy_errors = False  # already answered errors with error status codes

    def post(self, request):
        try:
            data = request.data
            
            video = writable(Video, request.user).select_related("owner").filter(id=data.get("id")).first()
            if not video:
                return JsonResponse({"status": "error", "type": "not_exist"}, status=500)

            # The runs cascade away with the row, so the ones to cancel are read first.
            active_runs = active_plugin_runs(PluginRun.objects.filter(video=video))
            file_size = video.file_size
            video_owner = video.owner
            video_id_hex = video.id.hex
            # The missing row is the "pending deletion" marker the tasks check, so it goes before
            # the cancel: a task that subscribes after the cancel was sent still finds it gone.
            count, _ = writable(Video, request.user).filter(id=video.id).delete()

            if count:
                if video.status == Video.STATUS_PROCESSING:
                    # NOTE: If a conversion is queued, Celery revoke prevents it from starting.
                    # If conversion is already running, the conversion task's watcher receives the message and kills the FFmpeg subprocess.
                    cancel_conversion(video, reason="video_delete")
                cancel_plugin_runs(active_runs, reason="video_delete")

                # Clean up files on disk
                try:
                    output_dir = media_dir_to_file(video_id_hex)
                    remove_dir(f"{output_dir}{video_id_hex}")
                    for ext in (video.ext, ".mp4", ".mkv", ".ogv"):
                        remove_file(media_path_to_file(video_id_hex, ext))
                except Exception:
                    files_removed = False
                    logger.exception("Failed to clean up video files after delete")
                else:
                    files_removed = True

                if video_owner:
                    release_used_storage(video_owner, file_size)
                log_event(logger, "video.delete", video_id=video_id_hex, storage_released=file_size,
                          files_removed=files_removed)
                return JsonResponse({"status": "ok"})

            return JsonResponse({"status": "error", "type": "not_exist"}, status=500)
        except Exception:
            logger.exception("Failed to delete video")
            return JsonResponse({"status": "error"}, status=500)
