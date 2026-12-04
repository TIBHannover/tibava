"""Embeddings a tracker exports per track (tracker/tracker.py), stored with the tracklets (BboxesData) and clustered
by team_clustering instead of crops (team/clustering.py)."""
import importlib.util
import sys
import tempfile
from collections import defaultdict
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

try:
    import gta_link  # noqa: F401
except ImportError:
    sys.path.insert(0, str(Path(__file__).parents[2] / "inference_ray/third_party/gta_link"))

from data import DataManager
from inference_ray.plugins.tracker.refine import GTALink
from inference_ray.plugins.tracker.relink import RelinkCfg
from inference_ray.plugins.tracker.tracker import Tracker, track_embeddings
from tests.plugins.test_crossing_relink import EMBEDDING, box, embeddings, swapped_state


def clusterer(**cfg):
    path = Path(__file__).parents[2] / "inference_ray/src/inference_ray/plugins/team/clustering.py"
    spec = importlib.util.spec_from_file_location("team_clustering_module", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.TeamClusterer(cfg)


def gta_link_without_encoder(relink):
    g = GTALink.__new__(GTALink)
    g.cut = {"thr": 0.3, "min_frames": 10, "near": 0.1, "min_absent": 10}
    g.relink, g._n_pieces, g.model_name = relink, 0, "osnet_ain_x1_0"
    g.cfg = SimpleNamespace(**GTALink.DEFAULTS)
    g.reset()
    return g


def tracklets_of(state, emb):
    from gta_link.Tracklet import Tracklet
    out = {}
    for f, fr in enumerate(state):
        for tid, b in zip(fr["track_ids"], fr["track_boxes"]):
            tid = int(tid)
            if tid not in out:
                out[tid] = Tracklet(tid, f, 1.0, list(b))
            else:
                out[tid].append_det(f, 1.0, list(b))
            out[tid].append_feat(emb[(f, tid)])
    return out


def test_median_of_normalised_embeddings_without_the_zero_ones():
    out = track_embeddings({1: [np.r_[2.0, 0, 0], np.r_[0.0, 0, 0], np.r_[1.0, 0.1, 0]], 2: [np.zeros(3)]})
    assert list(out) == [1] and out[1][1] == 2
    assert np.isclose(np.linalg.norm(out[1][0]), 1) and out[1][0][0] > 0.99


def player(v):
    return "A" if np.asarray(v) @ EMBEDDING["A"] > 0.9 else "B"


NEEDS_TORCH = pytest.mark.skipif(importlib.util.find_spec("torch") is None,
                                 reason="GTA-Link's connect step imports torch (CI runs torch-free)")


@pytest.mark.parametrize("relink", [RelinkCfg(thres=0.4), pytest.param(None, marks=NEEDS_TORCH)],
                         ids=["relink", "gta_link_connect"])
def test_each_output_track_gets_the_embeddings_of_its_own_boxes(relink):
    state = swapped_state()
    feats = defaultdict(list)
    out = gta_link_without_encoder(relink).connect(tracklets_of(state, embeddings(state)), len(state), 1e9, 1e9, feats)
    assert sorted(feats) == sorted(out)
    for t, rows in out.items():
        boxes = sorted("A" if np.allclose(b, box("A", f)) else "B" for f, b in rows)
        assert sorted(player(v) for v in feats[t]) == boxes


def test_after_relinking_each_track_exports_one_players_embedding():
    state = swapped_state()
    feats = defaultdict(list)
    gta_link_without_encoder(RelinkCfg(thres=0.4)).connect(tracklets_of(state, embeddings(state)), len(state),
                                                          1e9, 1e9, feats)
    assert sorted(player(m) for m, _ in track_embeddings(feats).values()) == ["A", "B"]


class _Tracker(Tracker):
    def preprocess(self, inputs, **kwargs):
        return inputs

    def process(self, inputs, **kwargs):
        return self.state


@pytest.mark.parametrize("export", [True, False])
def test_a_tracker_exports_embeddings_only_when_asked(export):
    t = _Tracker({"export_embeddings": export}, device="cpu")
    t.refiners = [SimpleNamespace(embeddings=lambda: ("m", {3: [np.r_[1.0, 0.0]]})), SimpleNamespace(refine=None)]
    exported = t.exported_embeddings()
    assert (exported is not None) == export
    if export:
        assert exported[0] == "m" and exported[1][3][1] == 1
    assert "export_embeddings" not in t.tracker_params


def test_a_tracker_can_supply_its_own_embeddings():
    class Own(_Tracker):
        def embeddings(self):
            return "own", {7: [np.r_[0.0, 1.0]]}
    assert Own({"export_embeddings": True}, device="cpu").exported_embeddings()[0] == "own"


def test_bboxes_data_keeps_the_embeddings_apart_from_the_boxes():
    manager = DataManager(tempfile.mkdtemp())
    emb = {"model_name": "osnet_ain_x1_0", "ids": [1, 4], "features": np.eye(2, 512), "counts": [30, 2]}
    with manager.create_data("BboxesData") as with_emb:
        with_emb.bboxes, with_emb.meta_data, with_emb.track_embeddings = "{}", "{}", emb
    with manager.create_data("BboxesData") as without:
        without.bboxes, without.meta_data = "{}", "{}"

    with manager.load(with_emb.id) as data:
        loaded = data.load_track_embeddings()
        assert "track_embeddings" not in data.to_dict()
    assert loaded["model_name"] == "osnet_ain_x1_0" and loaded["ids"].tolist() == [1, 4]
    assert loaded["counts"].tolist() == [30, 2] and np.array_equal(loaded["features"], np.eye(2, 512))
    with manager.load(without.id) as data:
        assert data.load_track_embeddings() is None


def test_team_clustering_takes_the_tracks_in_order_with_enough_boxes():
    stored = {"ids": np.array([5, 2, 9]), "features": np.eye(3, 4, dtype=np.float32), "counts": np.array([10, 1, 4])}
    out = clusterer(min_samples_per_track=2).stored_track_features(stored, [9, 2, 5, 7])
    assert list(out) == [9, 5] and np.array_equal(out[5], np.eye(3, 4)[0])


def test_team_clustering_splits_two_kits_from_stored_embeddings():
    rng = np.random.default_rng(0)
    kits = [np.r_[1.0, 0, 0, 0], np.r_[0, 1.0, 0, 0]]
    feats = np.stack([kits[i % 2] + rng.normal(0, 0.05, 4) for i in range(10)])
    feats /= np.linalg.norm(feats, axis=1, keepdims=True)
    stored = {"ids": np.arange(1, 11), "features": feats, "counts": np.full(10, 50)}
    c = clusterer(K=2, num_teams=2)
    teams = c.track_teams(c.stored_track_features(stored, list(range(1, 11))))
    assert len({teams[t] for t in range(1, 11, 2)}) == 1 and len({teams[t] for t in range(2, 11, 2)}) == 1
    assert teams[1] != teams[2]
