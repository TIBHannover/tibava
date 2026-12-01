"""HLS_ENCODER picks the video encoder of the HLS conversion; "auto" uses NVENC only when it works."""
import subprocess
import types

import pytest

from utils import video_converter
from tests.config.test_settings_local import LOCAL_ENV, load_settings


@pytest.fixture
def probe(monkeypatch):
    """Fake ffmpeg for the NVENC probe; records how often it ran."""
    calls = []

    def install(returncode=0, error=None):
        def run(command, **kwargs):
            calls.append(command)
            if error:
                raise error
            return types.SimpleNamespace(returncode=returncode, stderr="Cannot load libnvidia-encode.so.1")

        monkeypatch.setattr(video_converter.subprocess, "run", run)
        return calls

    video_converter.nvenc_available.cache_clear()
    yield install
    video_converter.nvenc_available.cache_clear()


def test_auto_uses_nvenc_when_the_probe_encodes(probe):
    """auto tries a tiny NVENC encode; if it works, the GPU encoder is used."""
    calls = probe(returncode=0)
    assert video_converter.resolve_hls_encoder("auto") == "nvenc"
    assert "h264_nvenc" in calls[0]


@pytest.mark.parametrize("failure", [{"returncode": 1}, {"error": FileNotFoundError("ffmpeg")},
                                     {"error": subprocess.TimeoutExpired("ffmpeg", 30)}])
def test_auto_falls_back_to_libx264(probe, failure):
    """A failing encode, a missing ffmpeg or a hanging probe all fall back to the CPU encoder."""
    probe(**failure)
    assert video_converter.resolve_hls_encoder("auto") == "x264"


def test_the_probe_runs_once_per_process(probe):
    """The probe result is cached, so a worker doesn't spawn an extra FFmpeg per conversion."""
    calls = probe(returncode=0)
    for _ in range(3):
        video_converter.resolve_hls_encoder("auto")
    assert len(calls) == 1


@pytest.mark.parametrize("setting", ["nvenc", "x264", " NVENC "])
def test_explicit_encoders_skip_the_probe(probe, setting):
    """An explicit setting (any case, surrounding spaces) is used as is, without probing."""
    calls = probe(returncode=1)
    assert video_converter.resolve_hls_encoder(setting) == setting.strip().lower()
    assert calls == []


def test_unknown_encoder_is_rejected():
    """A typo in HLS_ENCODER is an error, not a silent fallback."""
    with pytest.raises(ValueError):
        video_converter.resolve_hls_encoder("vaapi")


def test_encoder_options():
    """Both encoders target quality 23 (x264's CRF, NVENC's CQ)."""
    assert video_converter.hls_encoder_args("x264") == {"vcodec": "libx264", "crf": 23}
    assert video_converter.hls_encoder_args("nvenc") == {"vcodec": "h264_nvenc", "preset": "p4", "rc": "vbr", "cq": 23}


PRINT_HLS_ENCODER = "\nprint(json.dumps(s.HLS_ENCODER))"


def hls_encoder_setting(env):
    """HLS_ENCODER as settings.py reads it from ``env`` (a fresh interpreter, see test_settings_local.py)."""
    return load_settings(env, PRINT_HLS_ENCODER).stdout.strip().splitlines()[-1]


def test_the_setting_defaults_to_auto():
    assert hls_encoder_setting(LOCAL_ENV) == '"auto"'


def test_the_setting_is_read_from_the_environment():
    assert hls_encoder_setting({**LOCAL_ENV, "HLS_ENCODER": "x264"}) == '"x264"'


def test_an_unknown_setting_stops_the_backend_at_startup():
    """Caught when the settings load, not at the first upload's conversion."""
    result = load_settings({**LOCAL_ENV, "HLS_ENCODER": "vaapi"}, PRINT_HLS_ENCODER)
    assert result.returncode != 0 and "HLS_ENCODER" in result.stderr
