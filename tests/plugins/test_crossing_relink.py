"""Crossing cut and constrained re-linking of player tracks (inference_ray/plugins/tracker/crossings.py,
relink.py), and how GTA-Link reads their configuration (tracker/refine.py).

When two players cross, the tracker can swap their IDs. The fix runs in two steps:
- cut: every track is cut into pieces where it overlaps another one for a while (overlap rule), or where a
  neighbouring box vanishes or reappears (neighbour rule: the detector's NMS often drops one of two crossing
  players);
- relink: the pieces are joined again by appearance (ReID embeddings), never joining two pieces that share a frame.

The scenario used throughout (``swapped_state``): player A walks right, player B walks left, they overlap in
frames 50-69, and the tracker swapped them there. Each player has its own embedding, so relinking by appearance
can tell them apart again.
"""
import sys
from pathlib import Path

import numpy as np
import pytest

try:
    import gta_link  # noqa: F401  (the inference image installs it; the test environment uses the vendored copy)
except ImportError:
    sys.path.insert(0, str(Path(__file__).parents[2] / "inference_ray/third_party/gta_link"))

from inference_ray.plugins.tracker import crossings
from inference_ray.plugins.tracker.refine import GTALink
from inference_ray.plugins.tracker.relink import RelinkCfg, relink

N = 120                 # frames
CROSS = range(50, 70)   # the two players overlap here (20 frames)
EMBEDDING = {"A": np.r_[1.0, 0.0, 0.0, 0.0], "B": np.r_[0.0, 1.0, 0.0, 0.0]}

# overlap rule: IoU above 0.3 for at least 10 frames; neighbour rule: IoU above 0.1, gone for at least 10 frames
OVERLAP_IOU, OVERLAP_MIN_FRAMES = 0.3, 10
NEAR_IOU, MIN_ABSENT = 0.1, 10


def box(player, f):
    """tlwh of a player in frame f: A walks right, B walks left; in CROSS they stand almost on top of each other."""
    x = 100 + 4 * f if player == "A" else 580 - 4 * f
    if f in CROSS:
        x = 300 + (f - 60) * 0.5 + (0 if player == "A" else 5)
    return np.array([x, 200.0, 20.0, 50.0])


def swapped_state():
    """The tracker's output: track 1 follows A until the crossing and B after it, track 2 the other way round.
    Every frame lists A's box first."""
    state = []
    for f in range(N):
        a, b = (1, 2) if f < CROSS.start else (2, 1)
        state.append({"track_ids": np.array([a, b]), "track_boxes": np.stack([box("A", f), box("B", f)])})
    return state


def embeddings(state, noise=0.01, seed=0):
    """(frame, track id) -> a slightly noisy, normalised embedding of the player in that box."""
    rng = np.random.default_rng(seed)
    out = {}
    for f, frame in enumerate(state):
        for k, t in enumerate(frame["track_ids"]):
            e = EMBEDDING["A" if k == 0 else "B"] + rng.normal(0, noise, 4)
            out[(f, int(t))] = e / np.linalg.norm(e)
    return out


def players_of(groups):
    """Each output track -> the set of players its boxes belong to."""
    return [{"A" if np.allclose(b, box("A", f)) else "B" for f, b in rows} for rows in groups.values()]


def one_player_per_track(groups):
    return sorted(map(sorted, players_of(groups))) == [["A"], ["B"]]


def relinked(state, emb, cfg, near_iou=NEAR_IOU, min_absent=MIN_ABSENT):
    pieces, _ = crossings.cut(state, OVERLAP_IOU, OVERLAP_MIN_FRAMES, near_iou, min_absent)
    return relink(crossings.build_pieces(state, pieces, emb), cfg)


def test_the_scenario_has_both_players_in_each_track():
    """The starting point the cut and relink must repair: the swap mixed A and B in both tracks."""
    state = swapped_state()
    tracks = {t: [(f, frame["track_boxes"][k]) for f, frame in enumerate(state)
                  for k, i in enumerate(frame["track_ids"]) if i == t] for t in (1, 2)}
    assert all(p == {"A", "B"} for p in players_of(tracks))


# -- the cut rules -----------------------------------------------------------------------------------------------

def test_overlap_rule_cuts_both_tracks_where_the_overlap_starts():
    """A 20-frame overlap is at least OVERLAP_MIN_FRAMES long: both tracks get a cut at its first frame."""
    assert crossings.overlap_cuts(swapped_state(), OVERLAP_IOU, OVERLAP_MIN_FRAMES) == \
        {1: {CROSS.start}, 2: {CROSS.start}}


def test_overlap_rule_ignores_an_overlap_shorter_than_min_frames():
    """Players brushing past each other must not be cut: the overlap has to last min_frames."""
    assert crossings.overlap_cuts(swapped_state(), OVERLAP_IOU, len(CROSS) + 1) == {}


def drop_track_2(state, frames):
    """Track 2 lost behind track 1 in ``frames``, as when NMS keeps only one of two overlapping boxes."""
    for f in frames:
        keep = state[f]["track_ids"] != 2
        state[f] = {"track_ids": state[f]["track_ids"][keep], "track_boxes": state[f]["track_boxes"][keep]}
    return state


def test_neighbour_rule_cuts_where_an_overlapping_neighbour_vanishes():
    """Track 2 vanishes next to track 1 at frame 60 for 20 frames: track 1 is cut there."""
    state = drop_track_2(swapped_state(), range(60, 80))
    assert 60 in crossings.neighbour_cuts(state, NEAR_IOU, MIN_ABSENT)[1]


def test_neighbour_rule_ignores_a_neighbour_gone_for_less_than_min_absent():
    """A single missed detection between two players is no crossing: the neighbour has to stay gone min_absent
    frames (here 20 < 21)."""
    state = drop_track_2(swapped_state(), range(60, 80))
    assert crossings.neighbour_cuts(state, NEAR_IOU, 21) == {}


def test_both_rules_cut_the_two_tracks_into_four_pieces():
    """Each track is cut once at the crossing: before and after it."""
    _, n_pieces = crossings.cut(swapped_state(), OVERLAP_IOU, OVERLAP_MIN_FRAMES, NEAR_IOU, MIN_ABSENT)
    assert n_pieces == 4


# -- relinking ---------------------------------------------------------------------------------------------------

def test_cut_and_relink_undo_the_swap():
    """With default relinking, each output track follows one player from start to end."""
    state = swapped_state()
    assert one_player_per_track(relinked(state, embeddings(state), RelinkCfg(thres=0.4)))


@pytest.mark.parametrize("team", [True, False], ids=["team_rule", "no_team_rule"])
@pytest.mark.parametrize("reassign", [True, False], ids=["reassign", "no_reassign"])
def test_the_swap_is_undone_with_either_extra_rule_on_or_off(team, reassign):
    """The team cannot-link rule and the reassignment of leftover pieces are optional; appearance alone must
    still undo a clean swap. anchor_min_frames is lowered to 50 because the default (1000) exceeds this clip."""
    state = swapped_state()
    cfg = RelinkCfg(thres=0.4, team=team, reassign=reassign, anchor_min_frames=50)
    assert one_player_per_track(relinked(state, embeddings(state), cfg, near_iou=None))


def test_tracks_that_share_a_frame_never_merge():
    """Two players can't be one track: with identical appearance only the no-overlap rule keeps them apart."""
    state = swapped_state()
    same_look = {key: EMBEDDING["A"] for key in embeddings(state)}
    groups = relinked(state, same_look, RelinkCfg(thres=0.4, team=False, reassign=False), near_iou=None)
    for rows in groups.values():
        frames = [f for f, _ in rows]
        assert len(frames) == len(set(frames))


# -- configuration through GTA-Link ------------------------------------------------------------------------------

def test_gta_link_turns_the_cut_and_relink_settings_into_their_configs():
    """The API's names (iou, near_iou, ...) map to crossings.cut's arguments; relink's threshold is GTA-Link's
    merge_dist_thres (0.35 here)."""
    cut, rl = GTALink._parse_cut_relink({"enabled": True, "iou": 0.3, "min_frames": 10, "near_iou": None},
                                        {"enabled": True, "team": False}, 0.35)
    assert cut == {"thr": 0.3, "min_frames": 10, "near": None, "min_absent": 1}
    assert rl == RelinkCfg(thres=0.35, team=False)


def test_gta_link_without_cut_and_relink_connects_as_upstream():
    """Both off: GTA-Link's own connect step runs unchanged."""
    assert GTALink._parse_cut_relink({"enabled": False}, {"enabled": False}, 0.4) == (None, None)


def test_relink_takes_its_threshold_only_from_merge_dist_thres():
    """A second threshold under relink would silently disagree with GTA-Link's; it is refused."""
    with pytest.raises(ValueError, match="merge_dist_thres"):
        GTALink._parse_cut_relink(None, {"enabled": True, "thres": 0.5}, 0.4)


# -- the buffered merge is GTA-Link's merge ----------------------------------------------------------------------

def _heap_agglomerate(G, cfg, thres, feasible, absorb):
    """GTA-Link's merge as written upstream, the reference: every pair below the threshold on one heap, closest
    pair first; returns the merges in order as (kept, absorbed) indices."""
    import heapq
    n = len(G)
    alive, version = [True] * n, [0] * n
    sums = np.stack([g.sum for g in G])
    cnts = np.array([g.cnt for g in G])

    def dist_row(i):
        return 1.0 - (sums @ sums[i]) / (cnts * cnts[i])

    heap = []
    for i in range(n):
        d = dist_row(i)
        heap += [(float(d[j]), i, int(j), 0, 0) for j in np.nonzero(d < thres)[0] if j > i]
    heapq.heapify(heap)
    order = []
    while heap:
        d, i, j, vi, vj = heapq.heappop(heap)
        if not (alive[i] and alive[j] and version[i] == vi and version[j] == vj) or not feasible(G[i], G[j], cfg):
            continue
        absorb(G[i], G[j])
        order.append((i, j))
        sums[i], cnts[i] = G[i].sum, G[i].cnt
        alive[j] = False
        version[i] += 1
        di = dist_row(i)
        for k in np.nonzero(di < thres)[0]:
            k = int(k)
            if k != i and alive[k]:
                lo, hi = (i, k) if i < k else (k, i)
                heapq.heappush(heap, (float(di[k]), lo, hi, version[lo], version[hi]))
    return order


@pytest.mark.parametrize("seed", range(5))
@pytest.mark.parametrize("buffer", [1, 3, 64])
def test_buffered_merge_equals_the_heap_merge(seed, buffer):
    """relink._agglomerate keeps only each group's closest candidates instead of every pair (GTA-Link's heap
    grows quadratically: tens of millions of pairs for a 90-minute match). It must merge exactly the same groups.

    120 random tracklets of 6 players with close embeddings (as teammates have), every buffer size, with and
    without the team rule.
    """
    from inference_ray.plugins.tracker import relink as rl
    from gta_link.Tracklet import Tracklet

    rng = np.random.default_rng(seed)
    player_embeddings = rng.normal(size=(6, 8))
    tracklets = {}
    for p in range(1, 121):
        start, length = int(rng.integers(0, 400)), int(rng.integers(5, 60))
        t = Tracklet(p, start, 1.0, [0.0, 0.0, 1.0, 1.0])
        for f in range(start + 1, start + length):
            t.append_det(f, 1.0, [0.0, 0.0, 1.0, 1.0])
        player = player_embeddings[rng.integers(6)]
        for _ in range(length):
            t.append_feat(player + rng.normal(0, 0.6, 8))
        tracklets[p] = t
    cfg = RelinkCfg(thres=0.4, team=bool(seed % 2), reassign=False)
    teams = rl.piece_teams(tracklets, cfg.team_min_frames) if cfg.team else {}

    def groups():
        return [rl._Group(p, tracklets[p], teams.get(p)) for p in tracklets]

    def merged(G):
        return sorted(tuple(sorted(g.pieces)) for g in G)

    reference = groups()
    order = _heap_agglomerate(reference, cfg, cfg.thres, rl._feasible, rl._absorb)
    survivors = set(range(len(reference))) - {j for _, j in order}
    buffered = rl._agglomerate(groups(), cfg, cfg.thres, buffer=buffer)
    assert len(order) > 20                      # the case exercises the merge
    assert merged(buffered) == merged([reference[i] for i in survivors])
