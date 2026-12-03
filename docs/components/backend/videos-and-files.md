# Videos, uploads and files (backend)

Video upload and HLS conversion, exports, storage quota and orphan cleanup. Code: `backend/src/backend/backend/` (`tasks/convert_video.py`, `views/video*.py`, `utils/upload.py`, `utils/storage.py`, `cleanup.py`).

## HLS conversion

`tasks/convert_video.py`.

- **Formats**: every upload is re-encoded to H.264 yuv420p HLS (fMP4), so the plugins and the player only ever see that, and any container FFmpeg reads can be accepted. The list is `utils/upload.VIDEO_EXTENSIONS` (mirrored in `ModalVideoUpload.vue`). The metadata (fps, duration, displayed size after rotation) comes from ffprobe; `pix_fmt yuv420p` makes 10-bit HEVC/HDR phone and action-cam footage encodable with NVENC and playable in browsers.
- **Watchdog** (`ConversionWatchdog`): stops an FFmpeg that runs too long or no longer reports progress. Celery's `time_limit` / `soft_time_limit` are not enforced by the threads pool the workers use, and the task reads FFmpeg's progress with a blocking `readline()`. So a thread watches the clock and kills FFmpeg; the closed pipe then ends the read loop, and the task raises `ConversionTimeout` with `reason`. `deadline` is a `time.monotonic()` value for the whole conversion (`HLS_CONVERSION_TIMEOUT`), `stall_timeout` the seconds FFmpeg may stay silent (`HLS_STALL_TIMEOUT`; it writes a progress block about twice a second).
- **Cancellation**: the watcher (`convert_video_to_hls`) subscribes before the task first reads the video. `video/delete` deletes the row before it publishes the cancel, so a deletion is either seen by that read or arrives as a message; only a SUBSCRIBE still in flight can miss both, and the existence check in the progress loop covers that. The watcher kills FFmpeg the moment the cancel arrives; the watchdog also ends a conversion whose cancel was lost because Valkey was down.
- **Start-time guard**: the playlist and the media it points at have to agree on where the timeline begins. A mismatch produces an asset that downloads perfectly and renders nothing. Checking it turns that into a failed conversion the user can see, instead of a `DONE` video that silently refuses to play. A few frames of slack are normal; anything beyond the tolerance is the muxer writing nonsense (`utils.video_converter.probe_media_start`).

## Uploads and storage

- `utils/storage.py`: per-user storage quota. `used_storage_size` counts uploaded videos and tracking data. Uploads check the quota before anything is written, and the counter is changed with single UPDATE statements, so parallel requests cannot overwrite each other's changes. A video is counted before it can be seen, so a delete right after the upload releases it again.
- `models.delete_file`: runs for every delete, including cascades (deleting a user), the admin and the shell, so it removes everything the row owned: for a video also the converted archive and the HLS folder, which the video/delete view used to be the only one to remove.

## Orphan cleanup

`cleanup.py`: files that no database row refers to any more. Two folders are checked, both laid out as `<root>/<id[0:2]>/<id[2:4]>/<id>...`:

- `MEDIA_ROOT`: uploads. A video has its original `<id><ext>`, its HLS folder `<id>/` and its archive `<id>.tar.gz`; tracking data its file and meta file. Orphans come from uploads that failed half-way, killed conversions and rows removed without their files.
- `DATA_OUTPUT_PATH` (`/predictions`): plugin results. A result is `<data_id>.zip`; image results also have their images extracted next to them as `<image_id>.jpg`, which the frontend loads directly. Orphans come from tasks that stored data and then failed before creating the result rows, and from rows removed without their files.

Only entries that follow this layout and are older than a minimum age are considered, so a file that is being written right now, and anything else an operator put there, is left alone. Nothing is deleted when the tables are empty: that is a wrong database, not a folder full of orphans.

`find_upload_orphans()` also lists plugin-run upload folders (`plugin_uploads.py`) older than the minimum age and `PLUGIN_RUN_TIMEOUT`: `run_plugin` removes a run's folder when the run is over, so what is left belongs to a run whose worker died.

## Open TODOs

- `tasks/convert_video.py` › HLS options: tune the FFmpeg thread count (`"threads": 0`).
- `tasks/convert_video.py` › HLS options: decide on segmented `.m4s` output (`hls_flags: independent_segments`, `hls_segment_filename`) vs. a single fmp4 file.
- `tasks/convert_video.py` › archive: avoid wrapping everything into a `.tar` archive to send it via gRPC (see `video_asset_manager.py`, `video_asset_data.py`: manifest and media paths). That saves packing / unpacking on every transfer, but is a bad fit with segmented fmp4.
- `tasks/posdata_convert.py` › `upload_td`: tracking data goes through the FSHandler (zipped) on every upload. Consider transferring binaries.
- `models.py` › `Video.clone()`: never called, and it passes `to_dict()` output (with non-field keys such as `num_timelines`, `has_tracking_data`) straight into `objects.create`. Fix or remove it.
- `views/video_export.py` › CSV export: let the user choose which timelines are exported.
- `views/video_export.py` › ELAN export: timelines with duplicate names are skipped. Make the tier names unique instead.
- `views/video_export.py` › ELAN export: find out why zero-length segments (`start == end`) occur.
- `views/timeline_segment.py` › annotate views (4 places): validate the `name` / `color` dicts of the annotation categories.
- `views/user.py` › registration: email verification.
- `admin.py`: register the models in the Django admin (it is empty).
