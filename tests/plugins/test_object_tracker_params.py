"""object_tracker parameters (backend/serializers/object_tracker.py): what a request may set, and what the
server fills in.

The serializer turns a short request (a preset name and a few overrides) into the full parameter set the Ray plugin
runs with. Two rules run through it: model files come only from the server's presets (a request can't load a file
of its choice), and the defaults must match the Ray plugins' own.

Sections: player detector presets, sliced inference (SAHI), the ball detector, the ball tracker, camera motion,
the player trackers (ByteTrack, Deep-EIoU), ReID presets, GTA-Link's crossing cut and relink.
"""
import pytest

from backend.serializers.object_tracker import (
    DETECTOR_CHOICES,
    DETECTOR_DEFAULTS,
    REID_MODEL,
    ObjectTrackerSerializer,
    default_camera_motion_params,
    default_deep_eiou_params,
    default_kalman_ball_params,
)
from inference_ray.plugins.tracker.ball_tracker import DEFAULTS as BALL_TRACKER_DEFAULTS
from inference_ray.plugins.tracker.camera_motion import CameraMotionEstimator


def validate(params):
    """The validated parameters of a request that must be accepted."""
    s = ObjectTrackerSerializer(data=params)
    assert s.is_valid(), s.errors
    return s.validated_data


def errors(params):
    """The errors of a request that must be rejected."""
    s = ObjectTrackerSerializer(data=params)
    assert not s.is_valid()
    return s.errors


def detector_params(detector, **request_params):
    return validate({"detector": detector, "detector_params": request_params})["detector_params"]


# -- player detector presets -------------------------------------------------------------------------------------

def test_default_detector_is_yolox_sportsmot():
    """A request without a detector gets the SportsMOT YOLOX at its training resolution."""
    data = validate({"tracker": "deep_eiou"})
    assert data["detector"] == "yolox_sportsmot"
    p = data["detector_params"]
    assert p["checkpoint"] == "/models/yolox/mixsort_yolox_sports_mix.pth.tar" and p["test_size"] == [800, 1440]


@pytest.mark.parametrize("detector", DETECTOR_CHOICES)
def test_every_preset_validates_with_a_model_file_under_models(detector):
    """Each preset's checkpoint lies in /models (the Ray guard refuses anything else) and maps its classes."""
    p = detector_params(detector)
    assert p["checkpoint"].startswith("/models/") and p["output_class_mapping"]


@pytest.mark.parametrize("detector", DETECTOR_CHOICES)
def test_every_preset_runs_in_fp16_by_default(detector):
    """FP16 on CUDA (the plugins fall back to FP32 on the CPU); Ultralytics names the switch ``half``."""
    p = detector_params(detector)
    assert p["half"] if detector.startswith("yolo11") else p["fp16"]


@pytest.mark.parametrize("detector", ["yolo10", "yolo12", "yolo26", "rtdetr"])
def test_removed_presets_are_rejected(detector):
    """Old clients or stored requests naming a removed preset get a validation error, not a crash in Ray."""
    assert "detector" in errors({"detector": detector})


@pytest.mark.parametrize("detector", ["yolox_sn_player", "yolox_sn_ball", "yolox_sn_ball_zoom2"])
def test_yolox_sn_presets_keep_their_model_files(detector):
    """A request can't swap the preset's weights for another YOLOX model."""
    assert "detector_params" in errors({"detector": detector,
                                        "detector_params": {"model_path": "/models/yolox/yolox_x.pth"}})


def test_yolox_input_format_defaults_to_auto():
    """auto: the plugin picks the colour/scale convention the checkpoint was trained with."""
    assert detector_params("yolox")["input_format"] == "auto"


def test_yolox_input_format_can_be_set():
    assert detector_params("yolox", input_format="bgr255")["input_format"] == "bgr255"


def test_yolox_rejects_an_unknown_input_format():
    assert "detector_params" in errors({"detector": "yolox", "detector_params": {"input_format": "rgb"}})


def test_input_format_is_a_yolox_only_setting():
    """The other backends have no input convention to choose."""
    assert "detector_params" in errors({"detector": "rfdetr", "detector_params": {"input_format": "legacy"}})


def test_yolox_sn_player_preset():
    data = validate({"detector": "yolox_sn_player", "tracker": "deep_eiou",
                     "detector_params": {"confidence_threshold": 0.4}})
    p = data["detector_params"]
    assert p["checkpoint"] == "/models/yolox/yolox_l-sn-player-coco-ms08-16.pth" and p["model_path"] == "yolox-l"
    assert p["test_size"] == [736, 1280] and p["input_format"] == "auto"
    assert "sahi" not in p


def test_yolox_takes_the_confidence_threshold_under_its_own_name():
    """YOLOX names its threshold conf_thresh, so the API's confidence_threshold is stored under that name only."""
    p = validate({"detector": "yolox_sn_player", "detector_params": {"confidence_threshold": 0.4}})["detector_params"]
    assert p["conf_thresh"] == 0.4 and "conf" not in p


@pytest.mark.parametrize("detector, checkpoint, resolution, classes", [
    ("rfdetr", "/models/rf-detr/rfdetr-l-2026.pth", 1280, [1, 37]),
    ("rfdetr_sn_player", "/models/rf-detr/rfdetr_l-sn-player.pth", 1280, [0]),
    ("rfdetr_sn_ball", "/models/rf-detr/rfdetr_l-sn-ball.pth", 1920, [0]),
])
def test_rfdetr_presets(detector, checkpoint, resolution, classes):
    """RF-DETR needs a resolution divisible by 32."""
    p = detector_params(detector)
    assert (p["checkpoint"], p["resolution"], p["classes"]) == (checkpoint, resolution, classes)
    assert p["resolution"] % 32 == 0


@pytest.mark.parametrize("params", [
    pytest.param({"resolution": 1288}, id="old_resolution"),
    pytest.param({"classes": ["player"]}, id="class_names_instead_of_ids"),
])
def test_rfdetr_rejects_settings_of_older_clients(params):
    assert "detector_params" in errors({"detector": "rfdetr", "detector_params": params})


# -- sliced inference (SAHI) -------------------------------------------------------------------------------------

def test_sahi_is_validated_and_filled_with_defaults():
    """A request switching SAHI on with one change gets the remaining SAHI_DEFAULTS."""
    data = validate({"detector": "rfdetr", "tracker": "bytetrack", "ball_detector": "rfdetr",
                     "ball_detector_params": {"sahi": {"enabled": True, "full_frame": False}}})
    sahi = data["ball_detector_params"]["sahi"]
    assert sahi["enabled"] and not sahi["full_frame"]
    assert sahi["slice_size"] == [560, 560] and sahi["overlap"] == [0.2, 0.2]
    assert sahi["merge"] == "nmm" and sahi["match_metric"] == "ios" and sahi["match_threshold"] == 0.5


def test_sahi_on_the_ball_detector_leaves_the_player_detector_unsliced():
    data = validate({"detector": "rfdetr", "tracker": "bytetrack", "ball_detector": "rfdetr",
                     "ball_detector_params": {"sahi": {"enabled": True}}})
    assert "sahi" not in data["detector_params"]


@pytest.mark.parametrize("detector", ["yolox", "yolo11", "rfdetr"])
def test_sahi_works_for_every_detector_backend(detector):
    """Slicing wraps any backend, so every backend accepts a SAHI block."""
    p = detector_params(detector, sahi={"enabled": True, "slice_size": [540, 960]})
    assert p["sahi"]["slice_size"] == [540, 960]


@pytest.mark.parametrize("sahi", [
    pytest.param({"enabled": True, "tiles": 4}, id="tiles_not_a_list"),
    pytest.param({"merge": "wbf"}, id="unknown_merge"),
    pytest.param({"slice_size": [560]}, id="slice_size_not_h_w"),
])
def test_sahi_rejects_bad_values(sahi):
    assert "detector_params" in errors({"detector": "yolox", "detector_params": {"sahi": sahi}})


def test_sahi_tile_selection_and_border_rule_are_off_unless_set():
    sahi = detector_params("yolox", sahi={"enabled": True})["sahi"]
    assert sahi["tiles"] is None and sahi["drop_border_px"] is None


def test_sahi_tile_selection_and_border_rule_can_be_set():
    sahi = detector_params("yolox", sahi={"enabled": True, "tiles": [1, 0], "drop_border_px": 2})["sahi"]
    assert sahi["tiles"] == [1, 0] and sahi["drop_border_px"] == 2


@pytest.mark.parametrize("sahi", [
    pytest.param({"tiles": []}, id="no_tiles"),
    pytest.param({"tiles": [-1]}, id="negative_tile"),
    pytest.param({"drop_border_px": -1}, id="negative_border"),
])
def test_sahi_rejects_bad_tiles_and_border(sahi):
    assert "detector_params" in errors({"detector": "yolox", "detector_params": {"sahi": sahi}})


def test_yolox_sn_player_sahi_preset_runs_the_top_tiles_with_the_border_rule():
    """The sliced player preset: a fixed side camera sees small players only in the far (top) half, so only the
    top two tiles run, and fragments cut by a tile border are dropped (test_sliced_player_detector.py)."""
    p = validate({"detector": "yolox_sn_player_sahi", "tracker": "deep_eiou"})["detector_params"]
    assert p["checkpoint"] == "/models/yolox/yolox_l-sahi-sn-player.pth" and p["model_path"] == "yolox-l"
    assert p["test_size"] == [800, 1440] and p["fp16"] and p["conf_thresh"] == 0.35
    s = p["sahi"]
    assert s["enabled"] and s["full_frame"] and s["slice_size"] == [608, 1088] and s["tiles"] == [0, 1]
    assert (s["merge"], s["match_metric"], s["match_threshold"], s["drop_border_px"]) == ("nms", "iou", 0.45, 3)
    assert p["output_class_mapping"][0]["entity_type"] == "player"


def test_yolox_sn_player_sahi_can_run_all_tiles():
    """tiles None (all tiles) overrides the preset's top row; the border rule stays."""
    p = detector_params("yolox_sn_player_sahi", sahi={"tiles": None})
    assert p["sahi"]["tiles"] is None and p["sahi"]["drop_border_px"] == 3


# -- the ball detector -------------------------------------------------------------------------------------------

def test_ui_player_run_gets_the_kalman_ball_tracker_and_no_ball_detector():
    """The shape the frontend sends for a player run (usePluginParams.js), without ball_* keys: the player
    detector's ball candidates go to the default Kalman ball tracker."""
    data = validate({
        "fps": 1, "detector": "rfdetr", "tracker": "bytetrack",
        "detector_params": {"confidence_threshold": 0.5, "classes": [1]},
        "tracker_params": {"track_thresh": 0.4, "track_buffer": 300, "match_thresh": 0.8},
    })
    assert data["tracker_params"]["track_buffer"] == 300
    assert data["ball_detector"] is None and data["ball_detector_params"] == {}
    assert data["ball_tracker"] == "kalman"
    assert data["ball_tracker_params"] == default_kalman_ball_params
    assert data["camera_motion_params"] == default_camera_motion_params


@pytest.mark.parametrize("ball_detector", ["", "yolox_sn_ball"])
def test_ui_player_run_with_the_ball_detector_field(ball_detector):
    """The UI's ball detector field: "" is none, yolox_sn_ball gets its sliced preset."""
    data = validate({"fps": 30, "detector": "yolox_sn_player_sahi", "tracker": "deep_eiou",
                     "detector_params": {"classes": [0]}, "ball_detector": ball_detector})
    if ball_detector:
        assert data["ball_detector"] == "yolox_sn_ball" and data["ball_detector_params"]["sahi"]["enabled"]
    else:
        assert data["ball_detector"] is None and data["ball_detector_params"] == {}


def test_ui_ball_run_without_a_player_tracker():
    """The frontend's ball-only run: no player tracker parameters, the ball still tracked."""
    data = validate({"fps": 10, "detector": "yolo11", "detector_params": {"classes": [32]}})
    assert data["tracker_params"] == {}
    assert data["ball_tracker"] == "kalman"


def test_ball_detector_is_the_preset_restricted_to_its_ball_class():
    """A second instance of a preset that detects only balls, with the request's ball overrides."""
    data = validate({"detector": "rfdetr", "tracker": "bytetrack", "ball_detector": "rfdetr",
                     "ball_detector_params": {"confidence_threshold": 0.15}})
    p = data["ball_detector_params"]
    assert p["classes"] == [37] and p["conf"] == 0.15
    assert p["checkpoint"] == DETECTOR_DEFAULTS["rfdetr"]["checkpoint"]
    assert p["output_class_mapping"] == DETECTOR_DEFAULTS["rfdetr"]["output_class_mapping"]


def test_ball_overrides_do_not_reach_the_player_detector():
    data = validate({"detector": "rfdetr", "tracker": "bytetrack", "ball_detector": "rfdetr",
                     "ball_detector_params": {"confidence_threshold": 0.15}})
    assert data["detector_params"]["conf"] == DETECTOR_DEFAULTS["rfdetr"]["conf"]


def test_ball_detector_default_confidence_floor():
    """The ball detector keeps weak candidates (conf 0.1); the ball tracker gates them."""
    data = validate({"detector": "rfdetr", "tracker": "bytetrack", "ball_detector": "yolo11"})
    assert data["ball_detector_params"]["conf"] == 0.1 and data["ball_detector_params"]["classes"] == [32]


@pytest.mark.parametrize("detector, ball_detector, ball_class", [
    ("rfdetr_sn_player", "rfdetr_sn_ball", 0),
    ("rfdetr", "rfdetr", 37),
])
def test_rfdetr_ball_detectors_map_their_ball_class_to_the_ball(detector, ball_detector, ball_class):
    p = validate({"detector": detector, "ball_detector": ball_detector})["ball_detector_params"]
    assert p["classes"] == [ball_class] and p["output_class_mapping"][ball_class]["entity_type"] == "ball"


def test_yolox_sn_ball_preset_runs_sliced():
    """The SoccerNet ball model was trained on 560 px tiles, so it always runs sliced, without a whole-frame
    pass; the remaining SAHI keys come from SAHI_DEFAULTS."""
    data = validate({"detector": "yolox_sn_player", "tracker": "deep_eiou", "ball_detector": "yolox_sn_ball"})
    p = data["ball_detector_params"]
    assert p["checkpoint"] == "/models/yolox/yolox_l-sahi-sn-ball-native.pth" and p["test_size"] == [576, 576]
    assert p["sahi"]["enabled"] and not p["sahi"]["full_frame"] and p["sahi"]["slice_size"] == [560, 560]
    assert p["sahi"]["merge"] == "nmm" and p["sahi"]["overlap"] == [0.2, 0.2]
    assert p["output_class_mapping"][0]["entity_type"] == "ball"


def test_yolox_sn_ball_zoom2_preset_runs_sliced_at_twice_the_tile_size():
    """The zoom2 model sees each 560 px tile upscaled to 1120 px."""
    p = validate({"detector": "yolox_sn_player", "ball_detector": "yolox_sn_ball_zoom2"})["ball_detector_params"]
    assert p["checkpoint"] == "/models/yolox/yolox_l-sahi-sn-ball-zoom2.pth" and p["test_size"] == [1120, 1120]
    assert p["sahi"]["enabled"] and not p["sahi"]["full_frame"] and p["sahi"]["slice_size"] == [560, 560]


def test_partial_sahi_override_keeps_the_preset():
    """Changing the overlap must not switch off the preset's slicing or its whole-frame setting."""
    data = validate({"detector": "rfdetr", "ball_detector": "yolox_sn_ball",
                     "ball_detector_params": {"sahi": {"overlap": [0.3, 0.3]}, "conf_thresh": 0.2}})
    p = data["ball_detector_params"]
    assert p["sahi"]["enabled"] and not p["sahi"]["full_frame"] and p["sahi"]["overlap"] == [0.3, 0.3]
    assert p["conf_thresh"] == 0.2


def test_ball_detector_model_file_must_be_the_preset():
    errs = errors({"detector": "rfdetr", "tracker": "bytetrack", "ball_detector": "rfdetr",
                   "ball_detector_params": {"checkpoint": "/tmp/evil.pth"}})
    assert "ball_detector_params" in errs


@pytest.mark.parametrize("ball_detector", ["yolox", "yolox_dancetrack", "yolox_sn_player", "yolo11_sn_player",
                                           "rfdetr_sn_player", "rtdetr", "unknown"])
def test_ball_detector_needs_a_preset_with_a_ball_class(ball_detector):
    """Player-only models (and unknown names) would detect no ball at all."""
    assert "ball_detector" in errors({"detector": "rfdetr", "ball_detector": ball_detector})


def test_ball_detector_params_need_a_ball_detector():
    """Parameters for a ball detector that isn't run would be silently ignored; they are refused instead."""
    assert "ball_detector_params" in errors({"detector": "rfdetr", "ball_detector_params": {"conf": 0.2}})


# -- the ball tracker --------------------------------------------------------------------------------------------

def test_ball_tracker_defaults_match_the_plugin():
    """The backend lists only the overridable parameters, each with the Ray plugin's default."""
    assert default_kalman_ball_params == {k: BALL_TRACKER_DEFAULTS[k] for k in default_kalman_ball_params}


def test_every_overridable_ball_tracker_parameter_is_accepted():
    """Values come back typed (gate_px and min_fps as floats)."""
    data = validate({"detector": "rfdetr", "ball_tracker_params": {
        "min_conf": 0.05, "init_conf": 0.5, "gate_px": 80, "max_gap": 15, "player_hint": True,
        "decoy_tracklets": False, "min_fps": 12}})
    assert data["ball_tracker_params"] == {
        "min_conf": 0.05, "init_conf": 0.5, "gate_px": 80.0, "max_gap": 15, "player_hint": True,
        "decoy_tracklets": False, "min_fps": 12.0}


def test_ball_tracker_params_are_merged_with_the_defaults():
    p = validate({"detector": "rfdetr", "ball_tracker_params": {"init_conf": 0.5, "min_fps": 15}})["ball_tracker_params"]
    assert p["init_conf"] == 0.5 and p["min_fps"] == 15 and p["gate_px"] == default_kalman_ball_params["gate_px"]


@pytest.mark.parametrize("params", [
    pytest.param({"linking": "online"}, id="removed_linking"),
    pytest.param({"static_filter": True}, id="removed_static_filter"),
    pytest.param({"accel_px": 3.0}, id="internal_accel_px"),
    pytest.param({"gate": 10}, id="unknown_key"),
    pytest.param({"max_gap": 0}, id="max_gap_zero"),
    pytest.param({"gate_px": -1}, id="negative_gate"),
    pytest.param({"min_conf": 0.5, "init_conf": 0.4}, id="min_conf_above_init_conf"),
])
def test_ball_tracker_rejects_removed_internal_unknown_and_inconsistent_params(params):
    """New requests may only set the overridable parameters (the plugin itself still ignores removed ones in
    stored runs, see test_ball_tracker.py)."""
    assert "ball_tracker_params" in errors({"detector": "rfdetr", "ball_tracker_params": params})


def test_ball_tracker_can_be_switched_off():
    data = validate({"detector": "rfdetr", "ball_tracker": None})
    assert data["ball_tracker"] is None and data["ball_tracker_params"] == {}


def test_ball_tracker_params_need_a_ball_tracker():
    """Parameters for a tracker that isn't run would be silently ignored; they are refused instead."""
    assert "ball_tracker_params" in errors({"detector": "rfdetr", "ball_tracker": None,
                                            "ball_tracker_params": {"init_conf": 0.5}})


# -- camera motion (used by the ball tracker) --------------------------------------------------------------------

def test_camera_motion_defaults_match_the_plugin():
    assert default_camera_motion_params == CameraMotionEstimator.DEFAULTS


def test_camera_motion_params_are_merged_with_the_defaults():
    p = validate({"detector": "rfdetr", "camera_motion_params": {"features": "orb", "mode": "on"}})["camera_motion_params"]
    assert p["features"] == "orb" and p["mode"] == "on" and p["fb_px"] == default_camera_motion_params["fb_px"]


@pytest.mark.parametrize("params", [
    pytest.param({"features": "sift"}, id="unknown_features"),
    pytest.param({"mode": "always"}, id="unknown_mode"),
    pytest.param({"scale": 2.0}, id="upscaling"),
    pytest.param({"fb": 1.0}, id="unknown_key"),
])
def test_camera_motion_params_are_validated(params):
    assert "camera_motion_params" in errors({"detector": "rfdetr", "camera_motion_params": params})


def test_without_a_ball_tracker_no_camera_motion_is_estimated():
    """Only the ball tracker uses the camera's motion, so estimating it would be wasted work."""
    assert validate({"detector": "rfdetr", "ball_tracker": None})["camera_motion_params"] == {}


def test_camera_motion_params_need_a_ball_tracker():
    assert "camera_motion_params" in errors({"detector": "rfdetr", "ball_tracker": None,
                                             "camera_motion_params": {"mode": "on"}})


# -- player trackers: ByteTrack and Deep-EIoU --------------------------------------------------------------------

def test_bytetrack_buffer_default_is_five_seconds_at_30fps():
    """A player lost for up to 150 frames keeps their ID when they reappear."""
    assert validate({"detector": "rfdetr", "tracker": "bytetrack"})["tracker_params"]["track_buffer"] == 150


def test_bytetrack_rejects_unknown_keys():
    assert "tracker_params" in errors({"detector": "rfdetr", "tracker": "bytetrack",
                                       "tracker_params": {"buffer": 30}})


def test_bytetrack_runs_without_gta_link_and_interpolation_by_default():
    p = validate({"detector": "rfdetr", "tracker": "bytetrack"})["tracker_params"]
    assert not p["gta_link"]["enabled"] and not p["interpolation"]["enabled"]


def test_bytetrack_can_use_gta_link_with_the_preset_reid_model():
    p = validate({"detector": "rfdetr", "tracker": "bytetrack",
                  "tracker_params": {"gta_link": {"enabled": True}}})["tracker_params"]
    assert p["gta_link"]["enabled"] and p["gta_link"]["model_path"] == REID_MODEL["model_path"]


def test_deep_eiou_defaults_are_deep_eiou_then_gta_link_with_osnet_ain():
    """The default player pipeline: Deep-EIoU tracks, GTA-Link repairs ID switches, both with OSNet-AIN."""
    p = validate({"detector": "rfdetr", "tracker": "deep_eiou"})["tracker_params"]
    assert p == default_deep_eiou_params
    assert p["gta_link"]["enabled"] and not p["interpolation"]["enabled"]
    assert p["reid_model_path"] == p["gta_link"]["model_path"] == REID_MODEL["model_path"]


def test_deep_eiou_default_embedding_is_osnet_ain():
    p = validate({"detector": "yolox", "tracker": "deep_eiou"})["tracker_params"]
    assert p["reid_model_path"] == p["gta_link"]["model_path"] == "/models/reid/osnet_ain_ms_d_c.pth.tar"
    assert p["appearance_thresh"] == 0.25 and not p["reid_amp"]


def test_nested_overrides_keep_the_preset_model_files():
    """Overriding one GTA-Link or interpolation key merges into the preset instead of replacing the block."""
    p = validate({"detector": "rfdetr", "tracker": "deep_eiou", "tracker_params": {
        "track_buffer": 90, "gta_link": {"eps": 0.65}, "interpolation": {"enabled": True}}})["tracker_params"]
    assert p["track_buffer"] == 90 and p["gta_link"]["eps"] == 0.65 and p["gta_link"]["enabled"]
    assert p["gta_link"]["model_path"] == REID_MODEL["model_path"] and p["interpolation"]["n_dti"] == 20


@pytest.mark.parametrize("params", [
    pytest.param({"reid_model_path": "/tmp/evil.pth"}, id="own_reid_model"),
    pytest.param({"gta_link": {"model_path": "/tmp/evil.pth"}}, id="own_gta_link_model"),
    pytest.param({"track_thresh": 0.5}, id="bytetrack_key"),
    pytest.param({"track_low_thresh": 0.7, "track_high_thresh": 0.6}, id="low_above_high_threshold"),
])
def test_deep_eiou_rejects_model_files_unknown_keys_and_bad_thresholds(params):
    assert "tracker_params" in errors({"detector": "rfdetr", "tracker": "deep_eiou", "tracker_params": params})


def test_gta_link_merge_threshold_may_be_one():
    """merge_dist_thres is a cosine distance; 1.0 is the largest meaningful value."""
    assert validate({"detector": "yolox", "tracker": "deep_eiou",
                     "tracker_params": {"gta_link": {"merge_dist_thres": 1.0}}})


def test_gta_link_merge_threshold_above_one_is_rejected():
    assert "tracker_params" in errors({"detector": "yolox", "tracker": "deep_eiou",
                                       "tracker_params": {"gta_link": {"merge_dist_thres": 1.2}}})


# -- ReID presets ------------------------------------------------------------------------------------------------

def test_deep_eiou_reid_preset_sets_both_embeddings_and_its_tracker_settings():
    """One preset name sets the ReID model for Deep-EIoU and GTA-Link and the preset's tracker thresholds; the
    request's own values go on top, and the preset name itself is not passed on."""
    p = validate({"detector": "yolox", "tracker": "deep_eiou",
                  "tracker_params": {"reid_preset": "deit_l_sportsreid", "gta_link": {"min_len": 50}}})["tracker_params"]
    assert (p["reid_model_name"], p["reid_model_path"]) == ("deit_l_16_ls", "/models/reid/model_soup.deit_l.pth")
    assert (p["gta_link"]["model_name"], p["gta_link"]["model_path"]) == \
        ("deit_l_16_ls", "/models/reid/model_soup.deit_l.pth")
    assert p["reid_amp"] and p["gta_link"]["amp"]
    assert p["appearance_thresh"] == 0.35 and p["gta_link"]["eps"] == 0.7 and p["gta_link"]["merge_dist_thres"] == 0.5
    assert p["gta_link"]["min_len"] == 50 and p["gta_link"]["enabled"]
    assert "reid_preset" not in p


def test_reid_preset_settings_yield_to_the_request():
    p = validate({"detector": "yolox", "tracker": "deep_eiou",
                  "tracker_params": {"reid_preset": "deit_l_sportsreid", "appearance_thresh": 0.3,
                                     "reid_amp": False}})["tracker_params"]
    assert p["appearance_thresh"] == 0.3 and not p["reid_amp"]


def test_bytetrack_reid_preset_only_sets_gta_links_model():
    """ByteTrack itself uses no embeddings, so only GTA-Link gets the preset."""
    p = validate({"detector": "yolox", "tracker": "bytetrack",
                  "tracker_params": {"reid_preset": "osnet_sportsmot", "gta_link": {"enabled": True}}})["tracker_params"]
    assert p["gta_link"]["model_path"] == "/models/reid/sports_model.pth.tar-60" and p["gta_link"]["enabled"]
    assert "reid_model_path" not in p and "appearance_thresh" not in p


@pytest.mark.parametrize("tracker", ["bytetrack", "deep_eiou"])
def test_a_model_path_is_no_reid_preset(tracker):
    """Only preset names are accepted, so reid_preset can't be used to load a file."""
    assert "tracker_params" in errors({"detector": "yolox", "tracker": tracker,
                                       "tracker_params": {"reid_preset": "/models/reid/other.pth"}})


# -- GTA-Link: crossing cut and relink (test_crossing_relink.py) ---------------------------------------------------

def test_deep_eiou_cuts_at_crossings_and_relinks_by_default():
    g = validate({"detector": "rfdetr", "tracker": "deep_eiou"})["tracker_params"]["gta_link"]
    assert g["cut"]["enabled"] and g["relink"]["enabled"]
    assert (g["cut"]["iou"], g["cut"]["min_frames"], g["cut"]["near_iou"], g["cut"]["min_absent"]) == (0.3, 10, 0.1, 10)
    assert g["relink"]["team"] and g["relink"]["reassign"] and g["relink"]["anchor_min_frames"] == 1000


def test_bytetrack_gta_link_connects_as_upstream():
    """ByteTrack's (opt-in) GTA-Link keeps upstream's connect step: no cut, no constrained relink."""
    g = validate({"detector": "rfdetr", "tracker": "bytetrack"})["tracker_params"]["gta_link"]
    assert not g["cut"]["enabled"] and not g["relink"]["enabled"]


def test_partial_cut_and_relink_overrides_keep_the_preset():
    g = validate({"detector": "rfdetr", "tracker": "deep_eiou", "tracker_params": {
        "gta_link": {"cut": {"near_iou": None}, "relink": {"team": False}}}})["tracker_params"]["gta_link"]
    assert g["cut"]["enabled"] and g["cut"]["near_iou"] is None and g["cut"]["min_frames"] == 10
    assert g["relink"]["enabled"] and not g["relink"]["team"] and g["relink"]["reassign"]
    assert g["model_path"] == REID_MODEL["model_path"]


@pytest.mark.parametrize("gta_link", [
    pytest.param({"cut": {"overlap": 0.3}}, id="cut_unknown_key"),
    pytest.param({"relink": {"thres": 0.5}}, id="relink_own_threshold"),
    pytest.param({"relink": {"speed": True}}, id="relink_unknown_key"),
])
def test_cut_and_relink_reject_unknown_keys(gta_link):
    """relink's threshold is GTA-Link's merge_dist_thres; a second one is refused."""
    assert "tracker_params" in errors({"detector": "rfdetr", "tracker": "deep_eiou",
                                       "tracker_params": {"gta_link": gta_link}})
