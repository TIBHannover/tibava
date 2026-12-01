"""Uploads respect max_storage_size; plugin uploads respect max_file_size; usage can be recomputed."""
from io import StringIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command

from backend.models import TrackingData, Video
from tests.characterization.storage.test_storage_accounting import CSV_BYTES, VIDEO_BYTES, upload_video, used


def limit(user, max_storage=None, max_file=None):
    if max_storage is not None:
        user.max_storage_size = max_storage
    if max_file is not None:
        user.max_file_size = max_file
    user.save()


def test_video_upload_over_quota_is_rejected_before_writing(client, alice, settings, tmp_path):
    """Checked from the request's size before the file is stored, so a refused upload costs no disk."""
    settings.MEDIA_ROOT = f"{tmp_path}/"
    limit(alice, max_storage=len(VIDEO_BYTES) - 1)
    r = upload_video(client)
    assert (r.status_code, r.json()) == (413, {"status": "error", "type": "quota_exceeded"})
    assert list(tmp_path.rglob("*")) == []
    assert not Video.objects.filter(owner=alice).exists()
    assert used(alice) == 0


def test_video_upload_exactly_filling_the_quota_is_accepted(client, alice):
    """The quota is inclusive."""
    limit(alice, max_storage=len(VIDEO_BYTES))
    assert upload_video(client).json()["status"] == "ok"


def test_the_next_upload_after_a_full_quota_is_rejected(client, alice):
    """Earlier uploads count against the quota."""
    limit(alice, max_storage=len(VIDEO_BYTES))
    upload_video(client)
    assert upload_video(client, "w.mp4").status_code == 413


def test_tracking_upload_over_quota_is_rejected(client, alice):
    """Tracking data counts against the same quota as videos."""
    video = Video.objects.create(owner=alice, name="v", ext=".mp4", field_length=105.0, field_width=68.0)
    limit(alice, max_storage=len(CSV_BYTES) - 1)
    r = client.post("/tracking_data/upload", {"video_id": video.id.hex, "title": "t", "format": "kinexon",
                                              "file": SimpleUploadedFile("pos.csv", CSV_BYTES)})
    assert r.status_code == 413
    assert not TrackingData.objects.filter(owner=alice).exists()


def test_plugin_upload_is_capped_at_max_file_size(client, alice, enqueued_tasks):
    """Files sent with a plugin run aren't stored for good, so they are capped per file instead of counted."""
    video = Video.objects.create(owner=alice, name="v", ext=".mp4")
    limit(alice, max_file=10)
    r = client.post("/plugin/run/new", {"plugin": "object_tracker", "video_id": video.id.hex, "parameters": "{}",
                                        "file_extra": SimpleUploadedFile("big.bin", b"x" * 11)})
    assert (r.status_code, r.json()["type"]) == (413, "file_too_large")
    assert enqueued_tasks == []


def videos_and_tracking_data_of(user):
    """525 bytes of files that the user's used_storage_size (0) doesn't account for."""
    Video.objects.create(owner=user, name="v", ext=".mp4", file_size=500)
    TrackingData.objects.create(owner=user, name="t", ext=".csv", file_size=20, meta_file_size=5)


def test_recompute_storage_usage_only_reports_by_default(alice):
    """Read-only unless --apply: it lists each user's stored and recomputed usage."""
    videos_and_tracking_data_of(alice)
    out = StringIO()
    call_command("recompute_storage_usage", stdout=out)
    assert "alice: 0 -> 525 bytes" in out.getvalue()
    assert used(alice) == 0


def test_recompute_storage_usage_apply_writes_the_sum_of_the_files(alice):
    """Videos plus tracking data with their meta files."""
    videos_and_tracking_data_of(alice)
    call_command("recompute_storage_usage", apply=True, stdout=StringIO())
    assert used(alice) == 525
