import os
import re
import subprocess
import shutil
import time
import tarfile
import threading
import logging
from fractions import Fraction
from pathlib import Path
from typing import Any
import ffmpeg
from celery import shared_task
from django.conf import settings

from backend.utils import media_dir_to_file, media_path_to_file, publish_video
from backend.log_context import log_context, log_event
from backend.utils.events import cancellation_watcher
from backend.models import Video
from backend.plugin_manager import PluginManager
from utils.video_converter import (
    convert_to_hls, hls_encoder_args, probe_media_start, resolve_hls_encoder, terminate_process_group,
)

from backend.utils.eta import EtaEstimator


logger = logging.getLogger(__name__)

_DELETE_CHECK_INTERVAL = 5.0
_PROGRESS_STEP = 0.01  # only report conversion progress once it moved by at least 1%
# The converted asset's own timeline must line up with the one its playlist
# advertises (see the guard in convert_video_to_hls). A few frames of slack are
# normal; anything beyond this is the muxer writing nonsense.
_MAX_MEDIA_START_SECONDS = 1.0

# adds constants & regex for parsing FFmpeg progress
_FFMPEG_PROGRESS_KEYS = (
    "frame", "fps", "stream", "bitrate", "total_size", "out_time_us", "out_time_ms",
    "out_time", "dup_frames", "drop_frames", "speed", "progress",
)
_FFMPEG_PROGRESS_LINE = re.compile(
    r"^(" + "|".join(_FFMPEG_PROGRESS_KEYS) + r")[\w_]*="
)


class ConversionTimeout(RuntimeError):
    """The conversion ran into a limit of ConversionWatchdog."""


class ConversionWatchdog:
    """Stops an FFmpeg that runs too long (``deadline``, time.monotonic()) or stays silent for ``stall_timeout`` s.

    Celery's time limits aren't enforced by the threads pool, so this thread kills FFmpeg; the closed pipe ends
    the read loop and the task raises ConversionTimeout with ``reason``."""

    def __init__(self, kill, deadline, stall_timeout, interval=5.0):
        self.reason = None
        self._kill = kill
        self._deadline = deadline
        self._stall_timeout = stall_timeout
        self._interval = interval
        self._last_line = time.monotonic()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="hls-watchdog", daemon=True)

    def touch(self):
        """FFmpeg wrote a line."""
        self._last_line = time.monotonic()

    def check(self, now=None):
        """The limit that is exceeded at `now`: "timeout", "stalled" or None."""
        now = time.monotonic() if now is None else now
        if now >= self._deadline:
            return "timeout"
        if now - self._last_line >= self._stall_timeout:
            return "stalled"
        return None

    def _run(self):
        while not self._stop.wait(self._interval):
            reason = self.check()
            if reason:
                self.reason = reason
                self._kill()
                return

    def start(self):
        self._thread.start()

    def stop(self):
        self._stop.set()


def safe_delete(paths):
    if not isinstance(paths, (list, tuple, set)):
        paths = [paths]

    for fp in paths:
        if not fp:
            continue
        path = Path(fp)
        try:
            if path.is_file():
                path.unlink(missing_ok=True)
            elif path.is_dir():
                shutil.rmtree(path, ignore_errors=True)
            logger.debug(f"Deleted {path}")
        except Exception as e:
            logger.warning(f"Failed to delete {path}: {e}")

@shared_task
def cleanup_orphans():
    """Scheduled by Celery beat (CELERY_BEAT_SCHEDULE): report, and with ORPHAN_CLEANUP_DELETE
    remove, the files under MEDIA_ROOT and DATA_OUTPUT_PATH that belong to no row, and plugin-run
    uploads left by crashed workers (backend/cleanup.py)."""
    from backend.cleanup import cleanup_media_orphans, cleanup_prediction_orphans, cleanup_upload_orphans

    summary = {}
    for store, cleanup in (("media", cleanup_media_orphans), ("predictions", cleanup_prediction_orphans),
                           ("uploads", cleanup_upload_orphans)):
        count, size = cleanup()
        summary[store] = {"count": count, "size": size}
    return summary


def _report_conversion_progress(video_id_hex, progress, eta_seconds=None):
    """Persist & push HLS conversion progress (including ETA).
    Uses the Queryset update on purpose, since the video may have been deleted mid-conversion.
    """
    progress = max(0.0, min(1.0, progress))
    updated = Video.objects.filter(id=video_id_hex).update(
        progress=progress, eta_seconds=eta_seconds
    )
    if updated:
        # .update() bypasses post_save, so the live event is sent explicitly.
        publish_video(video_id_hex)
    return updated

def _manifest_references_singlefile(asset_dir: Path, manifest: Path):
    if not manifest.is_file() or manifest.stat().st_size == 0:
        raise RuntimeError(
            f"Missing or empty HLS manifest: {manifest}"
        )
        
    manifest_text = manifest.read_text(encoding="utf-8")
    if "#EXTM3U" not in manifest_text:
        raise RuntimeError(
            f"Invalid HLS manifest header: {manifest}"
        )
    if "#EXT-X-ENDLIST" not in manifest_text:
        raise RuntimeError(
            f"Incomplete HLS manifest: {manifest}"
        )
    if "#EXT-X-MAP" not in manifest_text:
        raise RuntimeError(
            f"fMP4 manifest has no EXT-X-MAP: {manifest}"
        )

    media_uris = [
        line.strip()
        for line in manifest_text.splitlines()
        if line.strip()
        and not line.startswith("#")
    ]
    if not media_uris:
        raise RuntimeError(
            f"No media URI found in HLS manifest: {manifest}"
        )
    # single_file mode should reference one physical media resource
    if len(set(media_uris)) != 1:
        raise RuntimeError(
            "Expected one single-file media resource, found: "
            f"{sorted(set(media_uris))}"
        )

    media_path = (asset_dir / media_uris[0]).resolve()
    if media_path.parent != asset_dir.resolve():
        raise RuntimeError(
            f"Manifest references a path outside asset directory: "
            f"{media_path}"
        )
    if not media_path.is_file() or media_path.stat().st_size == 0:
        raise RuntimeError(
            f"Missing or empty HLS media file: {media_path}"
        )

    return str(media_path)

def _manifest_references_segments(manifest: Path) -> tuple[Path, list[Path]]:
    """ Validate if all media files have been written properly to the asset dir. """
    text = manifest.read_text(encoding="utf-8")
    manifest_dir = manifest.parent.resolve()

    map_match = re.search(
        r'#EXT-X-MAP:URI="([^"]+)"',
        text,
    )

    if not map_match:
        raise RuntimeError(
            f"fMP4 manifest has no EXT-X-MAP: {manifest}"
        )

    init_path = (manifest_dir / map_match.group(1)).resolve()
    if init_path.parent != manifest_dir:
        raise RuntimeError("Manifest references an unsafe init path")
    if not init_path.is_file():
        raise RuntimeError(f"Missing fMP4 init segment: {init_path}")

    segments: list[Path] = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue

        segment = (manifest_dir / line).resolve()
        if segment.parent != manifest_dir:
            raise RuntimeError(
                "Manifest references an unsafe segment path"
            )
        segments.append(segment)

    if not segments:
        raise RuntimeError(
            f"No media segments listed in manifest: {manifest}"
        )

    missing = [str(path) for path in segments if not path.is_file()]
    if missing:
        raise RuntimeError(f"Missing HLS segments: {missing}")

    return init_path, segments

def _metadata(file_in: Path) -> tuple[float, float | None, Any]:
    """fps, duration (ms) and displayed (width, height) of the first video stream, by ffprobe for any container."""
    info = ffmpeg.probe(str(file_in), select_streams="v:0")
    if not info.get("streams"):
        raise RuntimeError(f"No video stream in {file_in}")
    return _stream_metadata(info["streams"][0], info.get("format", {}))


def _stream_metadata(stream: dict, fmt: dict) -> tuple[float, float | None, Any]:
    fps = next((float(Fraction(r)) for r in (stream.get("avg_frame_rate"), stream.get("r_frame_rate"))
                if r and r != "0/0"), None)
    if fps is None:
        raise RuntimeError("Unknown frame rate")
    duration = fmt.get("duration") or stream.get("duration")
    size = (int(stream["width"]), int(stream["height"]))
    rotation = next((d["rotation"] for d in stream.get("side_data_list", []) if "rotation" in d),
                    stream.get("tags", {}).get("rotate", 0))
    if abs(int(float(rotation))) % 180 == 90:  # FFmpeg auto-rotates on conversion
        size = size[::-1]
    return fps, float(duration) * 1000.0 if duration is not None else None, size

# No time_limit here: the threads pool ignores it. ConversionWatchdog enforces HLS_CONVERSION_TIMEOUT.
@shared_task(bind=True, queue="gpu")
def convert_video_to_hls(self, video_id_hex, original_ext, analyzers=None):
    ffmpeg = {}  # the FFmpeg process once it runs, for the cancel callback

    def kill_ffmpeg():
        if ffmpeg.get("proc") is not None:
            terminate_process_group(ffmpeg["proc"])

    # The watcher subscribes before the task first reads the video. video/delete deletes the
    # row before it publishes the cancel, so a deletion is either seen by that read or
    # arrives as a message. Only a SUBSCRIBE still in flight can miss both; the existence
    # check in the progress loop covers that.
    with log_context(video_id=video_id_hex, task_id=self.request.id), \
            cancellation_watcher("video", video_id_hex, on_cancel=kill_ffmpeg) as cancel_event:
        return _convert_video_to_hls(video_id_hex, original_ext, analyzers, cancel_event, ffmpeg)


def _cancelled(source, *paths):
    """The video was deleted while it was converted: drop what this task wrote, no error."""
    log_event(logger, "video.conversion.cancelled", source=source)
    safe_delete([p for p in paths if p])


def _convert_video_to_hls(video_id_hex, original_ext, analyzers, cancel_event, ffmpeg):
    started = time.monotonic()
    video_db = None
    ffmpeg_proc: subprocess.Popen[str] | None = None
    archive_path: Path | None = None
    asset_dir: Path | None = None
    file_in: Path | None = None

    try:
        video_db = Video.objects.filter(id=video_id_hex).first()
        if video_db is None:
            # deleted while queued, and the revoke came too late (or there was no task_id yet)
            _cancelled("deleted_before_start")
            return

        output_root = Path(media_dir_to_file(video_id_hex))
        file_in = Path(media_path_to_file(video_id_hex, original_ext))
        
        asset_dir = Path(os.path.join(output_root,video_id_hex))
        manifest = Path(os.path.join(asset_dir, f'{video_id_hex}.m3u8'))
        asset_dir.mkdir(parents=True, exist_ok=True)

        fps, duration_ms, size = _metadata(file_in)
        segment_time = 5
        gop = max(1, round(fps * segment_time))
        
        # NVENC or libx264 by HLS_ENCODER; decoding stays on the CPU either way
        encoder = resolve_hls_encoder(settings.HLS_ENCODER)
        fmp4 = True
        
        conversion_args = {
            "format": "hls",
            "threads": 0,
                # $ ps -ef | grep ffmpeg
                # $ top -H -p <ffmpeg_pid>
            "hls_playlist_type": "vod",
            "segment_time" : segment_time,
            # -------- output: video/audio options (vcodec and rate control: hls_encoder_args)
            **hls_encoder_args(encoder),
            "acodec" : "aac",
            "audio_bitrate" : "128k",
            # -------- HLS stuff
            "g": gop, # GOP size should match segment duration
            "keyint_min": gop, # same as GOP
            # "sc_threshold": 0, # no unpredictable keyframe insertions
            # -------- output compat
            "bf": 0, # no B-frames
            "pix_fmt": "yuv420p", # 8-bit 4:2:0: what browsers play and NVENC H.264 takes (not 10-bit HEVC/HDR)
            "loglevel": "error"
        }
        
        if fmp4:
            conversion_args.update({ 
                "hls_segment_type": "fmp4",
                "hls_flags" : "single_file+independent_segments",
                "hls_fmp4_init_filename": "init.mp4",
                # "hls_segment_filename": os.path.join(asset_dir, "segment_%05d.m4s")
            })
        else:
            conversion_args.update({ 
                "hls_segment_type": "mpegts",
                "hls_flags" : "independent_segments"
            })
            
        logger.info(
            "Starting HLS conversion for %s with %s: %s -> %s",
            video_id_hex,
            encoder,
            file_in,
            manifest,
        )

        # FFmpeg conversion uses a dedicated progress pipe so stderr can remain inherited
        ffmpeg_proc = convert_to_hls(
            str(file_in),
            str(manifest),
            asynchronous=True,
            **conversion_args,
        )
        ffmpeg["proc"] = ffmpeg_proc
        if cancel_event.is_set():
            # the cancel came before there was a process for on_cancel to stop
            terminate_process_group(ffmpeg_proc)
        
        # denominator for the conversion progress --> may be missing for some containers
        source_duration = duration_ms / 1000. if duration_ms is not None else None
        
        last_delete_check = 0.0
        last_reported = 0.0
        cancelled = False
    
        eta_estimator = EtaEstimator() # time ETA from here

        # The watcher (convert_video_to_hls) kills FFmpeg the moment video/delete publishes the cancel.
        # The watchdog kills it when the conversion takes too long or FFmpeg goes silent, which
        # also ends a conversion whose cancel was lost because Valkey was down.
        watchdog = ConversionWatchdog(
            kill=lambda: terminate_process_group(ffmpeg_proc),
            deadline=started + settings.HLS_CONVERSION_TIMEOUT,
            stall_timeout=settings.HLS_STALL_TIMEOUT,
        )
        try:
            watchdog.start()
            # drains ffmpeg's "-progress" output line by line; the read blocks, the watchdog unblocks it
            while True:
                line = ffmpeg_proc.stdout.readline()
                if not line:
                    if ffmpeg_proc.poll() is not None:
                        break
                    continue
                watchdog.touch()

                line = line.rstrip()
                is_progress_line = bool(_FFMPEG_PROGRESS_LINE.match(line)) # identifies progress lines
                
                if not is_progress_line:
                    # non-progress lines on stdout are unexpected; ignore quietly.
                    continue
                
                if line.startswith("out_time_us=") and source_duration:
                    try:
                        elapsed = int(line.split("=", 1)[1]) / 1_000_000.0
                    except ValueError:
                        elapsed = None
                    if elapsed is not None:
                        encoded_fraction = min(elapsed / float(source_duration), 1.0)
                        # reserves the last few percent for archive packing and writing metadata
                        progress = encoded_fraction * 0.95
                        if progress - last_reported >= _PROGRESS_STEP:
                            last_reported = progress
                            # ETA is estimated against the true encode fraction so it
                            # predicts when ffmpeg finishes, not when the scaled bar would reach 100%.
                            _report_conversion_progress(
                                video_id_hex,
                                progress,
                                eta_estimator.update(encoded_fraction),
                            )
                
                if line.startswith("progress="):
                    now = time.monotonic()
                    if now - last_delete_check >= _DELETE_CHECK_INTERVAL:
                        last_delete_check = now
                        # fallback existence check in case Valkey is unavailable.
                        if not Video.objects.filter(id=video_id_hex).exists():
                            cancelled = True
                            terminate_process_group(ffmpeg_proc)
                            break
            # drains any remaining stdout after FFmpeg exits.
            rest = ffmpeg_proc.stdout.read()
            if rest:
                for extra_line in rest.splitlines():
                    if not _FFMPEG_PROGRESS_LINE.match(extra_line):
                        logger.debug("[ffmpeg progress] %s", extra_line)    
        finally:
            watchdog.stop()
            if ffmpeg_proc.stdout:
                ffmpeg_proc.stdout.close() 
                
        cancelled = cancelled or cancel_event.is_set()
        
        # waits for the return code and raises on error if not cancelled
        rc = ffmpeg_proc.wait()
        if cancelled:
            _cancelled("valkey" if cancel_event.is_set() else "db_fallback", asset_dir)
            return
        if watchdog.reason:
            log_event(logger, "video.conversion.timeout", level=logging.ERROR, reason=watchdog.reason,
                      elapsed_seconds=round(time.monotonic() - started),
                      timeout_seconds=settings.HLS_CONVERSION_TIMEOUT, stall_seconds=settings.HLS_STALL_TIMEOUT)
            raise ConversionTimeout(f"HLS conversion stopped by the watchdog: {watchdog.reason}")
        if rc != 0:
            raise RuntimeError(
                f"FFmpeg exited with code {rc}"
            )        
            
        if not manifest.is_file() or manifest.stat().st_size == 0:
            raise RuntimeError(f"Missing or empty HLS manifest: {manifest}")
                        
        if fmp4:
            # NOTE: below line only relevant for segmented fmp4.
            # init_path, segments = _manifest_references_segments(manifest)
            media_path_for_db = _manifest_references_singlefile(asset_dir, manifest)
        else:
            segment_candidates = sorted(asset_dir.glob("*.ts"))
            if not segment_candidates:
                raise RuntimeError(
                    f"No MPEG-TS segments generated in {asset_dir}."
                )
            media_path_for_db = segment_candidates[0]

        # Playlist and media must agree on where the timeline begins; otherwise the asset plays nothing, so fail here.
        media_start = probe_media_start(str(media_path_for_db))
        if abs(media_start) > _MAX_MEDIA_START_SECONDS:
            raise RuntimeError(
                f"HLS media timeline starts at {media_start:.3f}s instead of 0, "
                f"playlist would be out of sync: {media_path_for_db}"
            )

        _report_conversion_progress(video_id_hex, 0.97, None)

        # The archive sent to the analyser.
        ext = ".tar.gz"
        archive_path = output_root / f"{video_id_hex}{ext}"
        temporary_archive = archive_path.with_suffix(".tar.gz.partial")

        with tarfile.open(temporary_archive, "w:gz") as tar:
            tar.add(asset_dir, arcname=".", recursive=True)
        os.replace(temporary_archive, archive_path)
        
        upd = Video.objects.filter(id=video_id_hex).update(
            ext=ext,
            fps=fps,
            duration=duration_ms,
            width=size[0] if size else None,
            height=size[1] if size else None,
            status=Video.STATUS_DONE,
            progress=1.0,
            eta_seconds=None,
            asset_dir=str(asset_dir),
            manifest_path=str(manifest),
            media_path=media_path_for_db,
        )

        if not upd:
            _cancelled("deleted_while_packing", archive_path, asset_dir)
            return

        # Queryset .update() doesn't fire post_save --> push the "done" state explicitly,
        # so the gallery card resolves itself without a reload.
        publish_video(video_id_hex)

        logger.info(
            "HLS conversion took %.2f seconds for %s",
            time.monotonic() - started,
            video_id_hex,
        )

        if video_db is not None and video_db.owner_id is not None:
            plugin_manager = PluginManager()
            # always runs "thumbnail" and "camera_motion_classification" (sets Video.camera_motion,
            # which the calibration plugins check for a static camera); plus any analyzers the upload asked for.
            for plugin in dict.fromkeys(["thumbnail", "camera_motion_classification", *(analyzers or [])]):
                if not plugin:
                    continue
                try:
                    plugin_manager.run(
                        plugin,
                        video=video_db,
                        user=video_db.owner,
                        run_async=True,
                    )
                except Exception:
                    logger.exception(
                        "Failed to schedule automatic plugin %s for %s",
                        plugin,
                        video_id_hex,
                    )

    except Exception as e:
        if not Video.objects.filter(id=video_id_hex).exists():
            # deleted meanwhile; the failure is most likely video/delete removing the files
            if ffmpeg_proc is not None:
                terminate_process_group(ffmpeg_proc)
            logger.debug("Conversion of a deleted video stopped with %r", e)
            _cancelled("deleted", archive_path, asset_dir)
            return

        logger.exception(
            "Video conversion failed: %s", 
            video_id_hex
        )
        
        if video_db is not None:
            Video.objects.filter(id=video_id_hex).update(
                status=Video.STATUS_ERROR,
                eta_seconds=None,
            )
            publish_video(video_id_hex)
            
        if ffmpeg_proc is not None:
            terminate_process_group(ffmpeg_proc)

        safe_delete([archive_path, asset_dir])
        raise

    finally:
        if ffmpeg_proc is not None:
            terminate_process_group(ffmpeg_proc)

        if file_in is not None:
            safe_delete(file_in)