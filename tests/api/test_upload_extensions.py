"""Uploads accept their formats whatever the case of the extension and the dots in the name.

Cameras name files `GX010001.MP4`, and users name them `u17.final.mp4`: both are mp4 files
and are stored as `<id>.mp4`.
"""
import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from backend.models import TrackingData, Video
from backend.utils import media_path_to_file
from backend.utils.upload import file_extension

VIDEO_FORMATS = (".mkv", ".mp4", ".ogv")


@pytest.mark.parametrize("name, expected", [
    ("match.mp4", ".mp4"),
    ("GX010001.MP4", ".mp4"),
    ("u17.final.mp4", ".mp4"),
    ("Spiel 2.5.2026.mkv", ".mkv"),
    ("match.avi", None),
    ("mp4", None),
    (".mp4", None),
    ("match.mp4.avi", None),
])
def test_file_extension_is_the_allowed_extension_the_name_ends_with(name, expected):
    """Matching ignores case and the dots before the extension; the result is lower case."""
    assert file_extension(name, VIDEO_FORMATS) == expected


def test_file_extension_without_an_allowlist_keeps_all_suffixes():
    """Uploads that accept any file (plugin runs) keep their full extension, as before."""
    assert file_extension("data.tar.gz") == ".tar.gz"


def test_a_single_extension_given_as_a_string_is_matched_whole():
    """A bare string is one extension, not a set of substrings."""
    assert file_extension("notes.ea", ".eaf") is None
    assert file_extension("notes.EAF", ".eaf") == ".eaf"


@pytest.mark.parametrize("name", ["GX010001.MP4", "u17.final.mp4"])
def test_video_upload_accepts_camera_and_dotted_names(client, alice, enqueued_tasks, name):
    """The video is stored and converted under the lower-case extension, whatever the name."""
    r = client.post("/video/upload", {"file": SimpleUploadedFile(name, b"\x00" * 100), "title": "match"})

    assert r.json()["status"] == "ok"
    video = Video.objects.get()
    assert video.ext == ".mp4"
    with open(media_path_to_file(video.id.hex, video.ext), "rb") as f:
        assert f.read() == b"\x00" * 100


def test_tracking_data_upload_accepts_dotted_names(client, alice, enqueued_tasks):
    """Position exports are often named like `game_1.positions.CSV`."""
    video = Video.objects.create(owner=alice, name="v", ext=".mp4", field_length=105.0, field_width=68.0)
    r = client.post("/tracking_data/upload", {"video_id": video.id.hex, "title": "t", "format": "kinexon",
                                              "file": SimpleUploadedFile("game_1.positions.CSV", b"a;b\n1;2\n")})

    assert r.json()["status"] == "ok", r.json()
    assert TrackingData.objects.get().ext == ".csv"


def test_timeline_import_rejects_files_that_are_not_eaf(client, alice):
    """The allowlist is a tuple: a name merely contained in ".eaf" is not accepted."""
    video = Video.objects.create(owner=alice, name="v", ext=".mp4")
    r = client.post("/timeline/import/eaf", {"video_id": video.id.hex,
                                             "file": SimpleUploadedFile("notes.ea", b"<ANNOTATION_DOCUMENT/>")})

    assert r.json()["type"] == "wrong_file_extension"
