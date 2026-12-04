"""Sliced (SAHI) inference for players (inference_ray/plugins/detector/slicing.py): running only some tiles
(``tiles``) and dropping the partial boxes at inner tile borders (``drop_border_px``).

A 1920x1080 frame is cut into a 2x2 grid of 1088x608 tiles (20 % overlap) plus one whole-frame pass, and the boxes
are merged with NMS. The detector is a stub that "detects" the white rectangles painted on a black frame, so the
expected boxes are exact.
"""
import importlib.util
import sys
from pathlib import Path

import numpy as np
import pytest

# loaded by path: the detector package imports torch, which the test environment does not install
_spec = importlib.util.spec_from_file_location(
    "sahi_slicing", Path(__file__).parents[2] / "inference_ray/src/inference_ray/plugins/detector/slicing.py")
slicing = sys.modules["sahi_slicing"] = importlib.util.module_from_spec(_spec)   # registered: its dataclass needs it
_spec.loader.exec_module(slicing)
SliceConfig, SlicedDetector, at_inner_border, slice_grid = (
    slicing.SliceConfig, slicing.SlicedDetector, slicing.at_inner_border, slicing.slice_grid)

H, W = 1080, 1920
TILE = (608, 1088)                         # (h, w)
TILE_0 = (0, 0, 1088, 608)                 # the top-left tile, xyxy
# the player preset's slicing (yolox_sn_player_sahi), without its tile selection and border rule
PLAYER_SAHI = {"enabled": True, "slice_size": list(TILE), "overlap": [0.2, 0.2], "full_frame": True,
               "merge": "nms", "match_metric": "iou", "match_threshold": 0.45}


class StubBackend:
    """Records the input sizes it sees and returns the boxes ``boxes(image)`` gives, in that image's pixels."""

    def __init__(self, boxes):
        self.boxes, self.seen, self.state, self.img_id = boxes, [], [], 0

    def preprocess(self, inputs):
        return inputs

    def run_inference(self, inputs):
        for image in inputs["frame"]:
            self.seen.append(image.shape[:2])
            self.state.append([{"xyxy": np.asarray(b, float), "conf": c, "cls_id": 0} for b, c in self.boxes(image)])
            self.img_id += 1


def frame_with(marks):
    """A black frame with a white rectangle per (x0, y0, x1, y1) mark."""
    f = np.zeros((H, W, 3), np.uint8)
    for x0, y0, x1, y1 in marks:
        f[y0:y1, x0:x1] = 255
    return f


def detect_marks(image):
    """Boxes of the white pixels per connected column run (enough for separated rectangles): a mark cut by the
    image's edge gives the box of the part inside."""
    ys, xs = np.nonzero(image[..., 0])
    if not len(xs):
        return []
    out, cols = [], np.unique(xs)
    runs = np.split(cols, np.nonzero(np.diff(cols) > 1)[0] + 1)
    for r in runs:
        m = (xs >= r[0]) & (xs <= r[-1])
        out.append(([r[0], ys[m].min(), r[-1] + 1, ys[m].max() + 1], 0.9))
    return out


def run(sahi, frame, batch_size=2):
    """Run the sliced detector over one frame; returns it (its merged boxes in .state[-1]) and the stub."""
    backend = StubBackend(detect_marks)
    det = SlicedDetector(backend, SliceConfig.from_cfg(sahi), batch_size)
    det.run_inference(det.preprocess({"frame": frame}))
    return det, backend


def merged_boxes(det):
    return [tuple(np.round(d["xyxy"]).astype(int)) for d in det.state[-1]]


# -- the grid and the tile selection -----------------------------------------------------------------------------

def test_the_grid_is_two_by_two_with_the_top_row_first():
    """``tiles`` indexes into this grid row by row, so [0, 1] is the top row (the far half of the pitch)."""
    assert slice_grid(H, W, TILE, (0.2, 0.2)) == \
        [(0, 0, 1088, 608), (832, 0, 1920, 608), (0, 472, 1088, 1080), (832, 472, 1920, 1080)]


def test_only_the_selected_tiles_run():
    """Two tiles and then the whole frame; the bottom row is never run, which saves half of the tile passes."""
    _, backend = run({**PLAYER_SAHI, "tiles": [0, 1]}, frame_with([]))
    assert backend.seen == [TILE, TILE, (H, W)]


def test_without_a_selection_every_tile_runs():
    _, backend = run(PLAYER_SAHI, frame_with([]))
    assert backend.seen == [TILE] * 4 + [(H, W)]


def test_a_tile_outside_the_grid_is_an_error():
    """The grid has tiles 0-3; asking for tile 4 is a configuration mistake, not a silently empty run."""
    with pytest.raises(ValueError, match="tiles"):
        run({**PLAYER_SAHI, "tiles": [4]}, frame_with([]))


# -- the border rule ---------------------------------------------------------------------------------------------

# A player across tile 0's right border (x 1088) but inside tile 1 (which starts at x 832): tile 0 sees only an
# 8 px fragment ending on its border, tile 1 and the whole-frame pass see the player whole.
PLAYER_ACROSS_THE_BORDER = (1080, 100, 1110, 160)


def test_without_the_border_rule_the_fragment_survives_the_merge():
    """Why the rule exists: the fragment's IoU with the whole box is below NMS's 0.45, so NMS keeps both and the
    player is counted twice."""
    det, _ = run({**PLAYER_SAHI, "tiles": [0, 1]}, frame_with([PLAYER_ACROSS_THE_BORDER]))
    assert len(det.state[-1]) == 2


def test_the_border_rule_drops_the_fragment_and_keeps_the_whole_player():
    det, _ = run({**PLAYER_SAHI, "tiles": [0, 1], "drop_border_px": 3}, frame_with([PLAYER_ACROSS_THE_BORDER]))
    assert merged_boxes(det) == [PLAYER_ACROSS_THE_BORDER]


@pytest.mark.parametrize("xyxy, dropped", [
    pytest.param([1060, 100, 1088, 160], True, id="ends_on_an_inner_border"),
    pytest.param([1060, 100, 1080, 160], False, id="8px_off_the_border"),
    pytest.param([0, 100, 20, 160], False, id="ends_on_the_frame_edge"),
])
def test_only_boxes_on_an_inner_tile_border_are_partial(xyxy, dropped):
    """A box on the frame's own edge is as whole as the frame shows it; no other tile would see more of it."""
    assert at_inner_border({"xyxy": xyxy}, TILE_0, (H, W), 3) is dropped


# -- configuration -----------------------------------------------------------------------------------------------

def test_tiles_are_deduplicated_and_sorted():
    cfg = SliceConfig.from_cfg({**PLAYER_SAHI, "tiles": [1, 0, 1], "drop_border_px": 3})
    assert cfg.tiles == (0, 1) and cfg.drop_border_px == 3.0


def test_tile_selection_and_border_rule_are_off_by_default():
    cfg = SliceConfig.from_cfg(PLAYER_SAHI)
    assert cfg.tiles is None and cfg.drop_border_px is None


@pytest.mark.parametrize("bad", [
    pytest.param({"tiles": []}, id="no_tiles"),
    pytest.param({"tiles": [-1]}, id="negative_tile"),
    pytest.param({"drop_border_px": -1}, id="negative_border"),
])
def test_invalid_tile_settings_are_rejected(bad):
    with pytest.raises(ValueError):
        SliceConfig.from_cfg({**PLAYER_SAHI, **bad})
