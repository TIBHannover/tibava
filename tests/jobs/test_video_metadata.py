"""The conversion reads fps, duration and size with ffprobe, the same for every container (T17)."""
import pytest

from backend.tasks.convert_video import _stream_metadata

STREAM = {"avg_frame_rate": "30000/1001", "r_frame_rate": "30000/1001", "width": 1920, "height": 1080}


def test_metadata_of_a_landscape_video():
    fps, duration_ms, size = _stream_metadata(STREAM, {"duration": "4.5"})
    assert (round(fps, 3), duration_ms, size) == (29.97, 4500.0, (1920, 1080))


@pytest.mark.parametrize("stream", [
    {**STREAM, "side_data_list": [{"side_data_type": "Display Matrix", "rotation": -90}]},
    {**STREAM, "tags": {"rotate": "270"}},
])
def test_a_rotated_phone_video_reports_its_displayed_size(stream):
    """FFmpeg auto-rotates during the conversion, so the stored size is the portrait one."""
    assert _stream_metadata(stream, {"duration": "1"})[2] == (1080, 1920)


def test_frame_rate_falls_back_to_r_frame_rate_and_duration_to_the_stream():
    fps, duration_ms, _ = _stream_metadata({**STREAM, "avg_frame_rate": "0/0", "r_frame_rate": "25/1", "duration": "2.5"}, {})
    assert (fps, duration_ms) == (25.0, 2500.0)


def test_unknown_duration_is_none_and_unknown_frame_rate_fails():
    assert _stream_metadata(STREAM, {})[1] is None
    with pytest.raises(RuntimeError):
        _stream_metadata({**STREAM, "avg_frame_rate": "0/0", "r_frame_rate": "0/0"}, {})
