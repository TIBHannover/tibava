from copy import deepcopy
from typing import Any, Dict, Iterable, Mapping
from rest_framework import serializers
from backend.plugin_manager import PluginManager
from .reid_models import (
    DEFAULT_REID_PRESET,
    REID_PRESET_CHOICES,
    REID_PRESETS,
    REID_TRACKER_DEFAULTS,
    reid_model,
)

DETECTOR_CHOICES = [
    "yolox",
    "yolox_l",
    "yolox_dancetrack",
    "yolox_sportsmot",  # people / multi-sport (one person class)
    "yolox_sn_player",
    "yolox_sn_player_sahi",
    "yolox_sn_ball",
    "yolox_sn_ball_zoom2",  # football (SoccerNet-GSR fine-tunes)
    "yolo11",
    "yolo11_l",
    "yolo11_sn_player",
    "rfdetr",
    "rfdetr_sn_player",
    "rfdetr_sn_ball",
]
DEFAULT_DETECTOR = "yolox_sportsmot"
TRACKER_CHOICES = ["bytetrack", "deep_eiou"]
BALL_TRACKER_CHOICES = ["kalman"]


default_yolox_params = {
    "batch_size": 1,
    "conf_thresh": 0.2,
    "nms_thresh": 0.4,
    "classes": [0],
    "fp16": True,  # on CUDA only
    "num_classes": 1,
    "decode": True,
    "model_path": "yolox-x",  # the model family; depth, width and the number of classes come from the checkpoint
    "checkpoint": "/models/yolox/bytetrack_x_mot17.pth.tar",
    "input_format": "auto",  # auto: read from the checkpoint (legacy RGB / ImageNet, or BGR 0-255); or force one
    "output_class_mapping": {
        -1: {"entity_type": "unknown", "default_team": -1},
        0: {"entity_type": "athlete", "default_team": 3},
    },
}

# The other ByteTrack / MixSort YOLOX person detectors (legacy input, one person class), at their training size.
# YOLOX-L MOT17: the lighter one, for CPU deployments.
default_yolox_l_params = {
    **default_yolox_params,
    "model_path": "yolox-l",
    "checkpoint": "/models/yolox/bytetrack_l_mot17.pth.tar",
}
# YOLOX-X DanceTrack: dancers, i.e. people of similar appearance in irregular motion and heavy occlusion.
default_yolox_dancetrack_params = {
    **default_yolox_params,
    "checkpoint": "/models/yolox/bytetrack_x_dancetrack.pth.tar",
    "test_size": [800, 1440],
}
# YOLOX-X SportsMOT (MixSort): players in broadcast basketball, volleyball and football; the default detector.
default_yolox_sportsmot_params = {
    **default_yolox_params,
    "checkpoint": "/models/yolox/mixsort_yolox_sports_mix.pth.tar",
    "test_size": [800, 1440],
}

# YOLOX-L fine-tuned on SoccerNet-GSR (broadcast football) for one person class, COCO initialisation, multi-scale
# training 0.8-1.6 at 736x1280 (BGR 0-255 input, read from the checkpoint's stem statistics).
default_yolox_sn_player_params = {
    "batch_size": 1,
    "conf_thresh": 0.35,
    "nms_thresh": 0.45,
    "classes": [0],
    "fp16": True,  # on CUDA only
    "num_classes": 1,
    "decode": True,
    "model_path": "yolox-l",
    "checkpoint": "/models/yolox/yolox_l-sn-player-coco-ms08-16.pth",
    "input_format": "auto",
    "test_size": [736, 1280],  # the training size
    "output_class_mapping": {
        -1: {"entity_type": "unknown", "default_team": -1},
        0: {"entity_type": "player", "default_team": 3},
    },
}

# YOLOX-L player model for fixed wide cameras, run sliced (SAHI), top row of tiles only (docs/components/backend/plugin-parameters.md, yolox_sn_player_sahi).
default_yolox_sn_player_sahi_params = {
    **default_yolox_sn_player_params,
    "batch_size": 2,  # tiles per forward pass: both tiles of a frame
    "fp16": True,  # on CUDA only
    "checkpoint": "/models/yolox/yolox_l-sahi-sn-player.pth",
    "test_size": [800, 1440],  # each 608x1088 tile zoomed x1.32
    "sahi": {
        "enabled": True,
        "slice_size": [608, 1088],
        "overlap": [0.2, 0.2],
        "full_frame": True,
        "tiles": [0, 1],  # top-row only
        "merge": "nms",
        "match_metric": "iou",
        "match_threshold": 0.45,  # the model's own NMS threshold
        "drop_border_px": 3,
    },
}

# YOLOX-L ball model trained on 560 px tiles of SoccerNet-GSR at native scale: it runs sliced (SAHI) and never on the
# whole frame, which would show it the ball 2-3x too small. 1920x1080 is 5 x 3 tiles per frame. A ball detector (ball_detector: yolox_sn_ball), or the detector of a ball-only run.
default_yolox_sn_ball_params = {
    "batch_size": 4,  # tiles per forward pass
    "conf_thresh": 0.1,  # the low confidence floor: the ball tracker gates weak candidates
    "nms_thresh": 0.45,
    "classes": [0],
    "fp16": True,  # on CUDA only; matched fp32 on this model family
    "num_classes": 1,
    "decode": True,
    "model_path": "yolox-l",
    "checkpoint": "/models/yolox/yolox_l-sahi-sn-ball-native.pth",
    "input_format": "auto",
    "test_size": [576, 576],  # each 560 px tile at native scale, as trained
    "sahi": {
        "enabled": True,
        "slice_size": [560, 560],
        "full_frame": False,
    },
    "output_class_mapping": {0: {"entity_type": "ball", "default_team": 0}},
}

# The same tiles enlarged x2 (560 -> 1120 px), with the model trained that way: about 4x the cost of yolox_sn_ball.
default_yolox_sn_ball_zoom2_params = {
    **default_yolox_sn_ball_params,
    "checkpoint": "/models/yolox/yolox_l-sahi-sn-ball-zoom2.pth",
    "test_size": [1120, 1120],
}

default_yolo11_params = {
    "batch_size": 1,
    "conf": 0.15,  # min confidence threshold [0.15 - 0.6]
    "iou": 0.4,  # threshold for NMS; lower values -> less detections [0.3 - 0.6]
    "agnostic_nms": False,  # class-agnostic NMS; merge overlapping boxes of different classes
    "classes": [
        0,
        32,
    ],  # filters predictions to specified class set: 'person','sports_ball' for COCO dataset
    "half": True,  # FP16, on CUDA only
    "imgsz": None,  # e.g. [640, 1280] or null to use img dims
    "max_det": 100,  # max amount of detections per frame
    "embed": None,  # specify layers from which to extract feature vectors or embeddings
    "verbose": False,
    "model_path": "yolo11",
    "checkpoint": "/models/yolo_ultra/yolo11x.pt",
    "output_class_mapping": {
        -1: {"entity_type": "unknown", "default_team": -1},
        0: {"entity_type": "athlete", "default_team": 3},
        32: {"entity_type": "ball", "default_team": 0},
    },
}

# YOLO11-L COCO: the lighter one, for CPU deployments.
default_yolo11_l_params = {
    **default_yolo11_params,
    "checkpoint": "/models/yolo_ultra/yolo11l.pt",
}

# YOLO11-X fine-tuned on SoccerNet-GSR for one person class (raw class 0), run at the frame's own size.
default_yolo11_sn_player_params = {
    **default_yolo11_params,
    "conf": 0.35,
    "iou": 0.45,
    "classes": [0],
    "checkpoint": "/models/yolo_ultra/yolo11x-sn-player-s05.pt",
    "output_class_mapping": {
        -1: {"entity_type": "unknown", "default_team": -1},
        0: {"entity_type": "player", "default_team": 3},
    },
}

# RF-DETR (rfdetr >= 1.5; the resolution must be a multiple of 32). The COCO model reports COCO category ids:
# 1 person, 37 sports ball. Runs at 1280 (trained at 704).
default_rfdetr_params = {
    "batch_size": 1,
    "conf": 0.5,
    "classes": [1, 37],
    "resolution": 1280,
    "verbose": False,
    "fp16": True,  # on CUDA only
    "model_path": "RFDETRLarge",
    "checkpoint": "/models/rf-detr/rfdetr-l-2026.pth",
    "output_class_mapping": {
        -1: {"entity_type": "unknown", "default_team": -1},
        1: {"entity_type": "athlete", "default_team": 3},
        37: {"entity_type": "ball", "default_team": 0},
    },
}

# RF-DETR-L fine-tuned on SoccerNet-GSR full frames, one class each (raw class 0), at its training resolution.
default_rfdetr_sn_player_params = {
    **default_rfdetr_params,
    "conf": 0.35,
    "classes": [0],
    "resolution": 1280,
    "fp16": True,  # on CUDA only
    "checkpoint": "/models/rf-detr/rfdetr_l-sn-player.pth",
    "output_class_mapping": {
        -1: {"entity_type": "unknown", "default_team": -1},
        0: {"entity_type": "player", "default_team": 3},
    },
}

default_rfdetr_sn_ball_params = {
    **default_rfdetr_params,
    "conf": 0.1,  # the low confidence floor: the ball tracker gates weak candidates
    "classes": [0],
    "resolution": 1920,
    "fp16": True,  # on CUDA only
    "checkpoint": "/models/rf-detr/rfdetr_l-sn-ball.pth",
    "output_class_mapping": {0: {"entity_type": "ball", "default_team": 0}},
}

# track_buffer counts frames at 30 fps (a duration: 150 = 5 s at any fps). Example settings: docs/components/backend/plugin-parameters.md (ByteTrack).
default_bytetrack_params = {
    "track_thresh": 0.45,  # tracking confidence threshold (0.6 = default)
    "track_buffer": 150,  # keep lost tracks this many frames at 30 fps (150 = 5 s)
    "match_thresh": 0.7,  # [0.8, 0.6, 0.4]; high = fewer ID switches, low -> More MOTA; IoU matching threshold for associating detections to existing tracks
    "mot20": False,  # 'True' skips fusing scores?
    "aspect_ratio_thresh": 5.0,  # reject tracking artifacts / FPs of unrealistic shape
    "min_box_area": 0,  # min box area thresholds (px^2)
    "export_embeddings": True,  # one embedding per track with the tracklets (with GTA-Link), for team_clustering
}

DETECTOR_DEFAULTS = {
    "yolox": default_yolox_params,
    "yolox_l": default_yolox_l_params,
    "yolox_dancetrack": default_yolox_dancetrack_params,
    "yolox_sportsmot": default_yolox_sportsmot_params,
    "yolox_sn_player": default_yolox_sn_player_params,
    "yolox_sn_player_sahi": default_yolox_sn_player_sahi_params,
    "yolox_sn_ball": default_yolox_sn_ball_params,
    "yolox_sn_ball_zoom2": default_yolox_sn_ball_zoom2_params,
    "yolo11": default_yolo11_params,
    "yolo11_l": default_yolo11_l_params,
    "yolo11_sn_player": default_yolo11_sn_player_params,
    "rfdetr": default_rfdetr_params,
    "rfdetr_sn_player": default_rfdetr_sn_player_params,
    "rfdetr_sn_ball": default_rfdetr_sn_ball_params,
}

# Offline refinements (inference_ray plugins/tracker/refine.py), available to every tracker. The ReID model files
# are fixed presets (reid_models.py; weights are unpickled when loaded, so a client must never choose the file):
# tracker_params.reid_preset picks one for Deep-EIoU and GTA-Link.
REID_MODEL = reid_model(DEFAULT_REID_PRESET)
# GTA-Link (third_party/gta_link): the general parameters of its README
default_gta_link_params = {
    "enabled": False,
    **REID_MODEL,
    "amp": False,  # fp16 autocast for the embeddings
    "use_split": True,
    "min_len": 100,  # tracklets shorter than this are not split
    "eps": 0.6,  # DBSCAN neighbourhood (cosine) when looking for identity switches
    "min_samples": 10,
    "max_k": 3,  # at most this many sub-tracklets per tracklet
    # scales the max exit / entry distance between merged tracklets; GTA-Link's connect step only (not the
    # re-linker), and it never rejects a pair at >= 1
    "spatial_factor": 1.0,
    "merge_dist_thres": 0.4,  # merge tracklets whose mean cosine distance is below this
    # cut the split tracklets where players cross, before connecting them (inference_ray tracker/crossings.py)
    "cut": {
        "enabled": False,
        "iou": 0.3,  # overlap rule: an episode of IoU > iou with another box ...
        "min_frames": 10,  # ... lasting at least this many frames cuts at its start
        "near_iou": 0.1,  # neighbour-change rule: a box overlapping by more than this vanishes / appears (null: off)
        "min_absent": 10,  # ... and stays absent at least this many frames
    },
    # connect with the constrained re-linker instead of GTA-Link's connect step (inference_ray tracker/relink.py);
    # its appearance threshold is merge_dist_thres
    "relink": {
        "enabled": False,
        "team": True,  # pieces of confidently different teams (K=2 on the embeddings) never merge
        "team_margin": 0.2,
        "team_min_frames": 15,
        "reassign": True,  # groups shorter than anchor_min_frames are dissolved, their pieces join the closest anchor
        "anchor_min_frames": 1000,
        "reassign_thres": 0.5,
    },
}
# linear interpolation of short gaps (Deep-EIoU's SportsMOT post-processing, re-implemented)
default_interpolation_params = {
    "enabled": False,
    "n_min": 5,  # only tracks with more boxes than this
    "n_dti": 20,  # fill gaps shorter than this many frames
    "distance_thres": 200,  # ... unless the box centre moves more than this (px) across the gap
}

# Deep-EIoU (re-implemented, inference_ray plugins/tracker/deep_eiou.py) -> GTA-Link, with OSNet-AIN MS+D+C
# embeddings in both. Tracker thresholds are upstream's SportsMOT setting; track_buffer counts frames at 30 fps.
default_deep_eiou_params = {
    "track_high_thresh": 0.6,  # first association: detections above this
    "track_low_thresh": 0.1,  # detections at or below are dropped; between low and high: second association
    "new_track_thresh": 0.7,  # an unmatched detection starts a track from this score on
    "track_buffer": 60,  # keep lost tracks this many frames at 30 fps (60 = 2 s)
    "match_thresh": 0.8,  # max fused cost of a first-round match
    "min_box_area": 10,  # output filter (px^2)
    "remove_edge_dets": False,  # drop detections touching the top / left image edge
    "with_reid": True,  # fuse appearance embeddings into the first-round cost
    "reid_model_name": REID_MODEL["model_name"],
    "reid_model_path": REID_MODEL["model_path"],
    "reid_amp": False,
    "proximity_thresh": 0.5,  # appearance only counts where the EIoU cost is at most this
    "appearance_thresh": 0.25,  # ... and the halved cosine distance at most this
    "export_embeddings": True,  # one embedding per track with the tracklets, for team_clustering
    "gta_link": {
        **default_gta_link_params,
        "enabled": True,
        "cut": {**default_gta_link_params["cut"], "enabled": True},
        "relink": {**default_gta_link_params["relink"], "enabled": True},
    },
    "interpolation": dict(default_interpolation_params),
}

TRACKER_DEFAULTS = {
    "bytetrack": {
        **default_bytetrack_params,
        "gta_link": dict(default_gta_link_params),
        "interpolation": dict(default_interpolation_params),
    },
    "deep_eiou": default_deep_eiou_params,
}

# Ball detector: another instance of a detector preset (same model files), with its own parameters. Only the
# detectors whose preset model has a ball class; the low confidence floor (0.10) is deliberate: the ball tracker gates
# weak candidates itself (min_conf / init_conf below).
BALL_DETECTOR_OVERRIDES = {
    "yolo11": {"classes": [32], "conf": 0.1},
    "yolo11_l": {"classes": [32], "conf": 0.1},
    "rfdetr": {"classes": [37], "conf": 0.1},
    "yolox_sn_ball": {},  # ball models already
    "yolox_sn_ball_zoom2": {},
    "rfdetr_sn_ball": {},
}
BALL_DETECTOR_CHOICES = list(BALL_DETECTOR_OVERRIDES)

# Kalman ball tracker (inference_ray plugins/tracker/ball_tracker.py). The plugin holds the defaults of all its
# parameters (ball_tracker.DEFAULTS); a request may override these few, which every run records. Frame-based values
# are given at 30 fps and scaled to the decoding rate by the plugin.
default_kalman_ball_params = {
    "min_conf": 0.10,  # candidates below are ignored
    "init_conf": 0.40,  # confidence of a sure detection; weaker ones need support from the ball's path
    "gate_px": 60.0,  # association radius around the predicted position (px / frame)
    "max_gap": 20,  # fill gaps up to this many frames within a track segment
    "player_hint": False,  # ball at a player's foot -> a kick may happen there (needs a player tracker)
    "decoy_tracklets": True,  # leave out spots where a still "ball" is seen for over a minute (cone, spare ball)
    "min_fps": 10.0,  # below this decoding rate the ball is not tracked (the candidates are written untracked)
}

BALL_TRACKER_DEFAULTS = {"kalman": default_kalman_ball_params}

# Camera motion for the ball tracker (inference_ray plugins/tracker/camera_motion.py): estimated in the detection
# loop, compensated by the ball tracker if the camera moves. Frame-based values are given at 30 fps.
default_camera_motion_params = {
    "mode": "auto",  # auto: pass the motion on only if the camera moves | on: always | off: skip the estimation
    "static_px": 0.5,  # auto: a step "moves" if the image corners shift by more than this (px) ...
    "moving_share": 0.02,  # ... and the camera moves if at least this share of the steps does
    "features": "klt",  # klt: corners tracked by optical flow | orb: descriptor matching
    "model": "auto",  # auto: similarity, or a homography where it explains clearly more point pairs
    "auto_margin": 0.1,  # auto: the homography needs this many more inliers (relative)
    "scale": 1.0,  # image scale for the points
    "max_corners": 2000,  # klt
    "min_distance": 8.0,  # klt: px at scale, between corners
    "fb_px": 1.0,  # klt: forward-backward limit (px at scale)
    "win": 21,  # klt: Lucas-Kanade window (px)
    "levels": 4,  # klt: Lucas-Kanade pyramid levels
    "max_features": 3000,  # orb
    "ratio": 0.75,  # orb: Lowe's ratio test
    "ransac_px": 3.0,  # RANSAC reprojection threshold (full-resolution px)
    "min_inliers": 30,
    "min_inlier_share": 0.25,
    "max_step": 0.1,  # largest plausible corner motion per frame, as a fraction of the image diagonal
    "max_scale_step": 0.05,  # largest plausible zoom per frame (relative)
    "box_margin": 0.15,  # masked detection boxes grow by this share of their size
}


class StrictSerializer(serializers.Serializer):
    """Rejects keys it does not declare (DRF drops them silently, and their default would be used)."""

    def to_internal_value(self, data):
        if not isinstance(data, Mapping):
            raise serializers.ValidationError(
                {"non_field_errors": ["Expected an object."]}
            )
        unknown = sorted(set(data) - set(self.fields))
        if unknown:
            raise serializers.ValidationError(
                {"non_field_errors": [f"Unknown parameters: {unknown}."]}
            )
        return super().to_internal_value(data)


# SAHI-style sliced inference (inference_ray plugins/detector/slicing.py), for any detector. The defaults are
# slicing.SliceConfig's. Costs ~(tiles + 1) plain passes per frame.
class SahiParamsSerializer(StrictSerializer):
    enabled = serializers.BooleanField(required=False)
    slice_size = serializers.ListField(  # [h, w] tile size in frame px; each tile is resized to the model input
        required=False,
        child=serializers.IntegerField(min_value=32),
        min_length=2,
        max_length=2,
    )
    overlap = serializers.ListField(  # [h, w] min. overlap ratio of neighbouring tiles
        required=False,
        child=serializers.FloatField(min_value=0.0, max_value=0.95),
        min_length=2,
        max_length=2,
    )
    full_frame = serializers.BooleanField(
        required=False
    )  # also detect on the whole frame
    tile_batch_size = serializers.IntegerField(
        required=False, allow_null=True, min_value=1
    )  # null: batch_size
    tile_classes = serializers.ListField(  # keep only these raw class ids from the tiles; null -> all
        required=False, allow_null=True, child=serializers.IntegerField(min_value=0)
    )
    merge = serializers.ChoiceField(choices=["nmm", "nms"], required=False)
    match_metric = serializers.ChoiceField(choices=["ios", "iou"], required=False)
    match_threshold = serializers.FloatField(
        required=False, min_value=0.0, max_value=1.0
    )
    class_agnostic = serializers.BooleanField(required=False)
    tiles = serializers.ListField(  # run only these tiles (row-major index in the grid); null -> all
        required=False, allow_null=True, allow_empty=False, child=serializers.IntegerField(min_value=0)
    )
    drop_border_px = serializers.FloatField(  # drop tile boxes this close to an inner tile border; null -> off
        required=False, allow_null=True, min_value=0.0
    )


# the values a run gets for every sahi key that neither the preset nor the request sets
SAHI_DEFAULTS = {
    "enabled": False,
    "slice_size": [560, 560],
    "overlap": [0.2, 0.2],
    "full_frame": True,
    "tile_batch_size": None,
    "tile_classes": None,
    "merge": "nmm",  # nmm: union of the matched boxes (SAHI default) | nms: keep the best box
    "match_metric": "ios",  # ios: intersection over the smaller box, matches boxes cut by a tile border | iou
    "match_threshold": 0.5,
    "class_agnostic": False,
    "tiles": None,
    "drop_border_px": None,
}


class DetectorParamsSerializer(serializers.Serializer):
    batch_size = serializers.IntegerField(required=False, min_value=1)
    checkpoint = serializers.CharField(required=False, allow_blank=False)

    confidence_threshold = serializers.FloatField(
        required=False,
        min_value=0.0,
        max_value=1.0,
        help_text="Optional model-agnostic confidence threshold alias.",
    )
    conf = serializers.FloatField(required=False, min_value=0.0, max_value=1.0)
    conf_thresh = serializers.FloatField(required=False, min_value=0.0, max_value=1.0)

    iou = serializers.FloatField(required=False, min_value=0.0, max_value=1.0)
    nms_thresh = serializers.FloatField(required=False, min_value=0.0, max_value=1.0)

    agnostic_nms = serializers.BooleanField(required=False)
    half = serializers.BooleanField(required=False)
    fp16 = serializers.BooleanField(required=False)
    decode = serializers.BooleanField(required=False)
    verbose = serializers.BooleanField(required=False)

    max_det = serializers.IntegerField(required=False, min_value=1)
    num_classes = serializers.IntegerField(required=False, min_value=1)

    classes = serializers.ListField(
        required=False,
        child=serializers.JSONField(),
        allow_empty=False,
    )

    embed = serializers.ListField(
        required=False,
        child=serializers.IntegerField(min_value=0),
        allow_empty=True,
    )

    imgsz = serializers.ListField(
        required=False,
        child=serializers.IntegerField(min_value=32),
        min_length=2,
        max_length=2,
        allow_empty=False,
    )

    test_size = serializers.ListField(
        required=False,
        child=serializers.IntegerField(min_value=32),
        min_length=2,
        max_length=2,
        allow_empty=False,
    )

    resolution = serializers.IntegerField(required=False, min_value=32)
    model_path = serializers.CharField(required=False, allow_blank=False)
    model_checkpoint = serializers.CharField(required=False, allow_blank=False)
    input_format = serializers.ChoiceField(
        choices=["auto", "legacy", "bgr255"], required=False
    )
    sahi = SahiParamsSerializer(required=False)

    def validate(self, attrs: Dict[str, Any]) -> Dict[str, Any]:
        if "confidence_threshold" in attrs:
            if "conf" in attrs or "conf_thresh" in attrs:
                raise serializers.ValidationError(
                    {
                        "confidence_threshold": [
                            "Use either confidence_threshold or a backend-specific confidence field, not both."
                        ]
                    }
                )
        return attrs


class GTALinkCutParamsSerializer(StrictSerializer):
    enabled = serializers.BooleanField(required=False)
    iou = serializers.FloatField(required=False, min_value=0.0, max_value=1.0)
    min_frames = serializers.IntegerField(required=False, min_value=1)
    near_iou = serializers.FloatField(required=False, allow_null=True, min_value=0.0, max_value=1.0)
    min_absent = serializers.IntegerField(required=False, min_value=1)


class GTALinkRelinkParamsSerializer(StrictSerializer):
    enabled = serializers.BooleanField(required=False)
    team = serializers.BooleanField(required=False)
    team_margin = serializers.FloatField(required=False, min_value=0.0, max_value=1.0)
    team_min_frames = serializers.IntegerField(required=False, min_value=1)
    reassign = serializers.BooleanField(required=False)
    anchor_min_frames = serializers.IntegerField(required=False, min_value=1)
    reassign_thres = serializers.FloatField(required=False, min_value=0.0, max_value=2.0)


class GTALinkParamsSerializer(StrictSerializer):
    enabled = serializers.BooleanField(required=False)
    amp = serializers.BooleanField(required=False)
    use_split = serializers.BooleanField(required=False)
    min_len = serializers.IntegerField(required=False, min_value=1)
    eps = serializers.FloatField(required=False, min_value=0.0, max_value=2.0)
    min_samples = serializers.IntegerField(required=False, min_value=1)
    max_k = serializers.IntegerField(required=False, min_value=1)
    spatial_factor = serializers.FloatField(required=False, min_value=0.0)
    # at most 1: tracklets sharing a frame are 1 apart, and merging such a pair fails GTA-Link's spatial check
    merge_dist_thres = serializers.FloatField(
        required=False, min_value=0.0, max_value=1.0
    )
    cut = GTALinkCutParamsSerializer(required=False)
    relink = GTALinkRelinkParamsSerializer(required=False)


class InterpolationParamsSerializer(StrictSerializer):
    enabled = serializers.BooleanField(required=False)
    n_min = serializers.IntegerField(required=False, min_value=0)
    n_dti = serializers.IntegerField(required=False, min_value=2)
    distance_thres = serializers.FloatField(required=False, min_value=0.0)


class TrackerParamsSerializer(StrictSerializer):
    """ByteTrack."""

    reid_preset = serializers.ChoiceField(
        choices=REID_PRESET_CHOICES, required=False
    )  # GTA-Link's embedding
    track_thresh = serializers.FloatField(required=False, min_value=0.0, max_value=1.0)
    track_buffer = serializers.IntegerField(required=False, min_value=1)
    match_thresh = serializers.FloatField(required=False, min_value=0.0, max_value=1.0)
    mot20 = serializers.BooleanField(required=False)
    aspect_ratio_thresh = serializers.FloatField(required=False, min_value=0.0)
    min_box_area = serializers.FloatField(required=False, min_value=0.0)
    export_embeddings = serializers.BooleanField(required=False)
    gta_link = GTALinkParamsSerializer(required=False)
    interpolation = InterpolationParamsSerializer(required=False)


class DeepEIoUParamsSerializer(StrictSerializer):
    reid_preset = serializers.ChoiceField(
        choices=REID_PRESET_CHOICES, required=False
    )  # Deep-EIoU's and GTA-Link's
    track_high_thresh = serializers.FloatField(
        required=False, min_value=0.0, max_value=1.0
    )
    track_low_thresh = serializers.FloatField(
        required=False, min_value=0.0, max_value=1.0
    )
    new_track_thresh = serializers.FloatField(
        required=False, min_value=0.0, max_value=1.0
    )
    track_buffer = serializers.IntegerField(required=False, min_value=1)
    match_thresh = serializers.FloatField(required=False, min_value=0.0, max_value=1.0)
    min_box_area = serializers.FloatField(required=False, min_value=0.0)
    remove_edge_dets = serializers.BooleanField(required=False)
    with_reid = serializers.BooleanField(required=False)
    reid_amp = serializers.BooleanField(required=False)
    proximity_thresh = serializers.FloatField(
        required=False, min_value=0.0, max_value=1.0
    )
    appearance_thresh = serializers.FloatField(
        required=False, min_value=0.0, max_value=1.0
    )
    export_embeddings = serializers.BooleanField(required=False)
    gta_link = GTALinkParamsSerializer(required=False)
    interpolation = InterpolationParamsSerializer(required=False)

    def validate(self, attrs):
        low = attrs.get(
            "track_low_thresh", default_deep_eiou_params["track_low_thresh"]
        )
        high = attrs.get(
            "track_high_thresh", default_deep_eiou_params["track_high_thresh"]
        )
        if low >= high:
            raise serializers.ValidationError(
                {
                    "track_low_thresh": [
                        "track_low_thresh must be below track_high_thresh."
                    ]
                }
            )
        return attrs


def json_safe(value):
    """Validated data (OrderedDicts, nested) as plain dicts / lists."""
    if isinstance(value, Mapping):
        return {k: json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_safe(v) for v in value]
    return value


TRACKER_PARAM_SERIALIZERS = {
    "bytetrack": TrackerParamsSerializer,
    "deep_eiou": DeepEIoUParamsSerializer,
}


class KalmanBallTrackerParamsSerializer(StrictSerializer):
    """The overridable ball tracker parameters (default_kalman_ball_params)."""

    min_conf = serializers.FloatField(required=False, min_value=0.0, max_value=1.0)
    init_conf = serializers.FloatField(required=False, min_value=0.0, max_value=1.0)
    gate_px = serializers.FloatField(required=False, min_value=0.0)
    max_gap = serializers.IntegerField(required=False, min_value=1)
    player_hint = serializers.BooleanField(required=False)
    decoy_tracklets = serializers.BooleanField(required=False)
    min_fps = serializers.FloatField(required=False, min_value=0.0)

    def validate(self, attrs: Dict[str, Any]) -> Dict[str, Any]:
        min_conf = attrs.get("min_conf", default_kalman_ball_params["min_conf"])
        init_conf = attrs.get("init_conf", default_kalman_ball_params["init_conf"])
        if init_conf <= min_conf:
            raise serializers.ValidationError(
                {"init_conf": ["init_conf must be greater than min_conf."]}
            )
        return attrs


class CameraMotionParamsSerializer(StrictSerializer):
    mode = serializers.ChoiceField(choices=["auto", "on", "off"], required=False)
    static_px = serializers.FloatField(required=False, min_value=0.0)
    moving_share = serializers.FloatField(required=False, min_value=0.0, max_value=1.0)
    features = serializers.ChoiceField(choices=["klt", "orb"], required=False)
    model = serializers.ChoiceField(
        choices=["auto", "homography", "affine", "similarity"], required=False
    )
    auto_margin = serializers.FloatField(required=False, min_value=0.0)
    scale = serializers.FloatField(required=False, min_value=0.1, max_value=1.0)
    max_corners = serializers.IntegerField(required=False, min_value=8)
    min_distance = serializers.FloatField(required=False, min_value=1.0)
    fb_px = serializers.FloatField(required=False, min_value=0.0)
    win = serializers.IntegerField(required=False, min_value=3)
    levels = serializers.IntegerField(required=False, min_value=0, max_value=8)
    max_features = serializers.IntegerField(required=False, min_value=8)
    ratio = serializers.FloatField(required=False, min_value=0.0, max_value=1.0)
    ransac_px = serializers.FloatField(required=False, min_value=0.0)
    min_inliers = serializers.IntegerField(required=False, min_value=4)
    min_inlier_share = serializers.FloatField(required=False, min_value=0.0, max_value=1.0)
    max_step = serializers.FloatField(required=False, min_value=0.0)
    max_scale_step = serializers.FloatField(required=False, min_value=0.0)
    box_margin = serializers.FloatField(required=False, min_value=0.0)


@PluginManager.export_serializer("object_tracker")
class ObjectTrackerSerializer(serializers.Serializer):
    fps = serializers.IntegerField(
        required=False, min_value=1, max_value=30, default=10
    )
    detector = serializers.ChoiceField(
        choices=DETECTOR_CHOICES,
        required=False,
        default=DEFAULT_DETECTOR,
    )
    tracker = serializers.ChoiceField(
        choices=TRACKER_CHOICES, required=False, default=None, allow_blank=True
    )
    detector_params = DetectorParamsSerializer(required=False, default=dict)
    # validated per tracker in validate() (TRACKER_PARAM_SERIALIZERS); deep_eiou is API-only for now
    tracker_params = serializers.DictField(required=False, default=dict)
    # API-only for now (the frontend does not send these): a second detector instance for the ball, and the
    # ball tracker. Without ball_detector the ball candidates are the detector's ball class.
    ball_detector = serializers.ChoiceField(
        choices=BALL_DETECTOR_CHOICES,
        required=False,
        default=None,
        allow_blank=True,
        allow_null=True,
    )
    ball_detector_params = DetectorParamsSerializer(required=False, default=dict)
    ball_tracker = serializers.ChoiceField(
        choices=BALL_TRACKER_CHOICES,
        required=False,
        default="kalman",
        allow_blank=True,
        allow_null=True,
    )
    ball_tracker_params = KalmanBallTrackerParamsSerializer(
        required=False, default=dict
    )
    # validated in validate(): merged with default_camera_motion_params; only used with a ball tracker
    camera_motion_params = serializers.DictField(required=False, default=dict)

    def validate(self, data: Dict[str, Any]) -> Dict[str, Any]:
        detector = data.get("detector", DEFAULT_DETECTOR)
        tracker = data.get("tracker", "bytetrack")

        detector_params = data.get("detector_params", {})
        tracker_params = data.get("tracker_params", {})

        detector_validator = self._get_detector_validator(detector)
        detector_validator(detector_params)
        self._validate_model_files(detector, detector_params)

        data["detector_params"] = self.build_detector_runtime_params(
            detector=detector,
            user_params=detector_params,
        )
        if tracker not in (None, ""):
            tracker_params = self._validated_group(
                "tracker_params", TRACKER_PARAM_SERIALIZERS[tracker], tracker_params
            )
            tracker_validator = self._get_tracker_validator(tracker)
            tracker_validator(tracker_params)
            data["tracker_params"] = self.build_tracker_runtime_params(
                tracker=tracker,
                user_params=tracker_params,
            )
        else:
            if tracker_params:
                raise serializers.ValidationError(
                    {
                        "tracker_params": [
                            "tracker_params cannot be provided when tracker is null or omitted."
                        ]
                    }
                )
            data["tracker_params"] = {}

        ball_detector = data.get("ball_detector")
        ball_detector_params = data.get("ball_detector_params", {})
        if ball_detector not in (None, ""):
            self._validate_as_group(
                "ball_detector_params",
                self._get_detector_validator(ball_detector),
                ball_detector_params,
            )
            self._validate_as_group(
                "ball_detector_params",
                lambda p: self._validate_model_files(ball_detector, p),
                ball_detector_params,
            )
            data["ball_detector_params"] = self.build_ball_detector_runtime_params(
                detector=ball_detector,
                user_params=ball_detector_params,
            )
        else:
            if ball_detector_params:
                raise serializers.ValidationError(
                    {
                        "ball_detector_params": [
                            "ball_detector_params cannot be provided when ball_detector is null or omitted."
                        ]
                    }
                )
            data["ball_detector"] = None
            data["ball_detector_params"] = {}

        ball_tracker = data.get("ball_tracker")
        ball_tracker_params = data.get("ball_tracker_params", {})
        if ball_tracker not in (None, ""):
            data["ball_tracker_params"] = self._merge_with_presets(
                BALL_TRACKER_DEFAULTS, ball_tracker, ball_tracker_params
            )
        else:
            if ball_tracker_params:
                raise serializers.ValidationError(
                    {
                        "ball_tracker_params": [
                            "ball_tracker_params cannot be provided when ball_tracker is null."
                        ]
                    }
                )
            data["ball_tracker"] = None
            data["ball_tracker_params"] = {}

        camera_motion_params = data.get("camera_motion_params", {})
        if data["ball_tracker"] is not None:
            data["camera_motion_params"] = {
                **default_camera_motion_params,
                **self._validated_group(
                    "camera_motion_params", CameraMotionParamsSerializer, camera_motion_params
                ),
            }
        else:
            if camera_motion_params:
                raise serializers.ValidationError(
                    {
                        "camera_motion_params": [
                            "camera_motion_params cannot be provided when ball_tracker is null."
                        ]
                    }
                )
            data["camera_motion_params"] = {}

        return data

    @classmethod
    def build_ball_detector_runtime_params(
        cls,
        detector: str,
        user_params: Mapping[str, Any] | None = None,
    ) -> Dict[str, Any]:
        """The detector preset with the ball overrides (classes, confidence floor), then the user's values."""
        presets = {
            detector: {
                **deepcopy(dict(DETECTOR_DEFAULTS[detector])),
                **deepcopy(BALL_DETECTOR_OVERRIDES[detector]),
            }
        }
        return cls._normalize_detector_params(
            detector, cls._merge_with_presets(presets, detector, user_params)
        )

    @staticmethod
    def _validate_as_group(
        group_name: str, validator, params: Mapping[str, Any]
    ) -> None:
        """Run a detector_params validator on another parameter group, reporting errors under that group."""
        try:
            validator(params)
        except serializers.ValidationError as ex:
            detail = (
                ex.detail.get("detector_params", ex.detail)
                if isinstance(ex.detail, dict)
                else ex.detail
            )
            raise serializers.ValidationError({group_name: detail})

    @classmethod
    def build_detector_runtime_params(
        cls,
        detector: str,
        user_params: Mapping[str, Any] | None = None,
    ) -> Dict[str, Any]:
        params = cls._merge_with_presets(DETECTOR_DEFAULTS, detector, user_params)
        return cls._normalize_detector_params(detector, params)

    @classmethod
    def build_tracker_runtime_params(
        cls,
        tracker: str,
        user_params: Mapping[str, Any] | None = None,
    ) -> Dict[str, Any]:
        user_params = dict(user_params or {})
        preset = cls._with_reid_preset(
            TRACKER_DEFAULTS[tracker], user_params.pop("reid_preset", None)
        )
        return cls._merge_with_presets({tracker: preset}, tracker, user_params, deep=True)

    @staticmethod
    def _with_reid_preset(
        tracker_preset: Mapping[str, Any], reid_preset: str | None
    ) -> Dict[str, Any]:
        """The tracker preset with another embedding: its model files and fp16 setting in Deep-EIoU and GTA-Link,
        then the tracker settings that go with it (REID_TRACKER_DEFAULTS)."""
        out = deepcopy(dict(tracker_preset))
        if reid_preset in (None, ""):
            return out
        model, amp = REID_PRESETS[reid_preset], bool(
            REID_PRESETS[reid_preset].get("amp", False)
        )
        if "reid_model_path" in out:
            out.update(
                reid_model_name=model["model_name"],
                reid_model_path=model["model_path"],
                reid_amp=amp,
            )
        out["gta_link"] = {
            **out["gta_link"],
            "model_name": model["model_name"],
            "model_path": model["model_path"],
            "amp": amp,
        }
        for k, v in REID_TRACKER_DEFAULTS.get(reid_preset, {}).items():
            if isinstance(v, Mapping):
                out[k] = {**out[k], **v}
            elif k in out:
                out[k] = v
        return out

    @staticmethod
    def _validated_group(
        group_name: str, serializer_cls, params: Mapping[str, Any]
    ) -> Dict[str, Any]:
        s = serializer_cls(data=params)
        if not s.is_valid():
            raise serializers.ValidationError({group_name: s.errors})
        return json_safe(s.validated_data)

    @staticmethod
    def _merge_with_presets(
        presets: Mapping[str, Mapping[str, Any]],
        key: str,
        user_params: Mapping[str, Any] | None,
        deep: bool = False,
    ) -> Dict[str, Any]:
        """The preset with the user's values. Nested groups (gta_link, interpolation, sahi) are merged key by key, so
        the preset's model files stay; with ``deep``, at every level (gta_link.cut, gta_link.relink)."""

        def merge(base: Mapping[str, Any], user: Mapping[str, Any]) -> Dict[str, Any]:
            out = dict(base)
            for k, v in dict(user).items():
                if isinstance(v, Mapping) and isinstance(out.get(k), Mapping):
                    out[k] = merge(out[k], v) if deep else {**out[k], **dict(v)}
                else:
                    out[k] = v
            return out

        return merge(deepcopy(dict(presets[key])), user_params or {})

    @classmethod
    def _normalize_detector_params(
        cls, detector: str, params: Dict[str, Any]
    ) -> Dict[str, Any]:
        params = deepcopy(params)
        if "sahi" in params:
            params["sahi"] = {**SAHI_DEFAULTS, **json_safe(params["sahi"])}

        confidence_threshold = params.pop("confidence_threshold", None)
        if confidence_threshold is not None:
            if detector.startswith("yolox"):
                params["conf_thresh"] = confidence_threshold
            else:
                params["conf"] = confidence_threshold
        return params

    # Model files are fixed per detector preset: weights are unpickled when loaded, so a
    # client must never choose the file.
    MODEL_FILE_KEYS = ("checkpoint", "model_path", "model_checkpoint")

    def _validate_model_files(self, detector: str, params: Mapping[str, Any]) -> None:
        preset = DETECTOR_DEFAULTS[detector]
        for key in self.MODEL_FILE_KEYS:
            if key in params and params[key] != preset.get(key):
                self._raise_field_error(
                    "detector_params",
                    key,
                    f"Only the preset {key} of detector '{detector}' is allowed.",
                )

    def _get_detector_validator(self, detector: str):
        # by model family: every preset name starts with its family's
        for family, validator in (
            ("yolox", self._validate_yolox_params),
            ("yolo11", self._validate_yoloultra_params),
            ("rfdetr", self._validate_rfdetr_params),
        ):
            if detector.startswith(family):
                return validator
        raise KeyError(detector)

    def _get_tracker_validator(self, tracker: str):
        mapping = {
            "bytetrack": self._validate_bytetrack_params,
            "deep_eiou": lambda params: None,  # DeepEIoUParamsSerializer.validate
        }
        return mapping[tracker]

    def _validate_yolox_params(self, params: Mapping[str, Any]) -> None:
        allowed = {
            "batch_size",
            "conf_thresh",
            "nms_thresh",
            "fp16",
            "classes",
            "num_classes",
            "decode",
            "test_size",
            "model_path",
            "model_checkpoint",
            "confidence_threshold",
            "output_class_mapping",
            "input_format",
            "sahi",
        }
        self._reject_unknown_keys("detector_params", params, allowed)

        test_size = params.get("test_size")
        if test_size is not None:
            h, w = test_size
            if h % 32 != 0 or w % 32 != 0:
                self._raise_field_error(
                    "detector_params",
                    "test_size",
                    "YOLOX test_size should typically be divisible by 32.",
                )

    def _validate_yoloultra_params(self, params: Mapping[str, Any]) -> None:
        allowed = {
            "batch_size",
            "conf",
            "iou",
            "agnostic_nms",
            "classes",
            "half",
            "imgsz",
            "max_det",
            "embed",
            "verbose",
            "checkpoint",
            "confidence_threshold",
            "output_class_mapping",
            "sahi",
        }
        self._reject_unknown_keys("detector_params", params, allowed)

        classes = params.get("classes")
        if classes is not None and not all(isinstance(x, int) for x in classes):
            self._raise_field_error(
                "detector_params",
                "classes",
                "Ultralytics detectors expect integer class IDs.",
            )

        imgsz = params.get("imgsz")
        if imgsz is not None:
            h, w = imgsz
            if h % 32 != 0 or w % 32 != 0:
                self._raise_field_error(
                    "detector_params",
                    "imgsz",
                    "imgsz should typically use stride-compatible values, usually divisible by 32.",
                )

    def _validate_rfdetr_params(self, params: Mapping[str, Any]) -> None:
        allowed = {
            "batch_size",
            "conf",
            "classes",
            "max_det",
            "resolution",
            "verbose",
            "checkpoint",
            "confidence_threshold",
            "output_class_mapping",
            "sahi",
        }
        self._reject_unknown_keys("detector_params", params, allowed)

        classes = params.get("classes")
        if classes is not None and not all(isinstance(x, int) for x in classes):
            self._raise_field_error(
                "detector_params", "classes", "RF-DETR expects integer class IDs."
            )

        resolution = params.get("resolution")
        if resolution is not None and resolution % 32 != 0:
            self._raise_field_error(
                "detector_params",
                "resolution",
                "RF-DETR resolution must be divisible by 32.",
            )

    def _validate_bytetrack_params(self, params: Mapping[str, Any]) -> None:
        allowed = {
            "reid_preset",
            "track_thresh",
            "track_buffer",
            "match_thresh",
            "mot20",
            "aspect_ratio_thresh",
            "min_box_area",
            "export_embeddings",
            "gta_link",
            "interpolation",
        }
        self._reject_unknown_keys("tracker_params", params, allowed)

        track_thresh = params.get("track_thresh")
        match_thresh = params.get("match_thresh")
        if (
            track_thresh is not None
            and match_thresh is not None
            and match_thresh < track_thresh
        ):
            self._raise_field_error(
                "tracker_params",
                "match_thresh",
                "match_thresh should usually be greater than or equal to track_thresh.",
            )

    @staticmethod
    def _reject_unknown_keys(
        group_name: str,
        payload: Mapping[str, Any],
        allowed: Iterable[str],
    ) -> None:
        unknown = sorted(set(payload.keys()) - set(allowed))
        if unknown:
            raise serializers.ValidationError(
                {
                    group_name: {
                        "non_field_errors": [
                            f"Unknown parameters: {unknown}. Allowed keys: {sorted(set(allowed))}"
                        ]
                    }
                }
            )

    @staticmethod
    def _raise_field_error(group_name: str, field_name: str, message: str) -> None:
        raise serializers.ValidationError({group_name: {field_name: [message]}})
