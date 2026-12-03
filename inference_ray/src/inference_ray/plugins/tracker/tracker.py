import numpy as np

from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional, Tuple


class Tracker(ABC):
    """Interface of the player trackers run by ``object_tracker``: ``process`` appends one ``track_frame`` per
    input frame to ``self.state``; ``finalize`` runs the offline refinements (docs/components/inference/tracking.md, Refinement)."""

    def __init__(self, tracker_params: Dict[Any, Any], device: str = "cuda", **kwargs):
        if device != "cpu":
            import torch

            device = device if torch.cuda.is_available() else "cpu"
        self.device = device
        self.tracker_params = dict(tracker_params)
        self.state: List[Dict[str, Any]] = list()
        self.frame_id = 0
        self.export_embeddings = bool(self.tracker_params.pop("export_embeddings", False))
        from .refine import build_refiners

        # offline refinement stages, in the order they run in finalize
        self.refiners = [r for r in build_refiners(self.tracker_params, self.device) if r is not None]

    @abstractmethod
    def preprocess(self, inputs: Dict[Any, Any], **kwargs) -> Dict[Any, Any]:
        """Bring the detections into the format the tracker consumes."""

    @abstractmethod
    def process(self, inputs: Dict[Any, Any], **kwargs) -> List[Dict[str, Any]]:
        """Track the given frames; appends one ``track_frame`` per input frame to ``self.state``.

        Args: Dict[str, Any]
            'detections': per-frame lists of detector dicts ({'xyxy', 'xywh', 'cls_id', 'conf'})
            'image_shape': (H, W) of the video frames
            'det_shape': (H, W) of the detector's coordinate space
        """

    def finalize(self) -> List[Dict[str, Any]]:
        """Post-hoc refinement after the last frame (the caller runs it once). Replaces ``self.state`` with new
        frame dicts: GTA-Link renumbers the track ids."""
        for refiner in self.refiners:
            self.state = refiner.refine(self.state)
        return self.state

    def embeddings(self) -> Optional[Tuple[str, Dict[int, List[np.ndarray]]]]:
        """(model name, {track id: embeddings of its boxes}) of the final tracks, or None: from the last refiner
        that provides them. A tracker with its own appearance model can override this."""
        for refiner in reversed(self.refiners):
            emb = refiner.embeddings() if hasattr(refiner, "embeddings") else None
            if emb:
                return emb
        return None

    def exported_embeddings(self) -> Optional[Tuple[str, Dict[int, Tuple[np.ndarray, int]]]]:
        """With ``export_embeddings``: (model name, {track id: (median embedding, boxes)}) for later stages."""
        emb = self.embeddings() if self.export_embeddings else None
        return None if emb is None else (emb[0], track_embeddings(emb[1]))

    def _record(self, track_results: Dict[str, Any], frame=None) -> None:
        """Append one frame's tracks; ``frame`` (HWC uint8 RGB) goes to the refiners that observe it (GTA-Link)."""
        self.state.append(track_results)
        for refiner in self.refiners:
            if hasattr(refiner, "observe"):
                if frame is None:
                    raise ValueError(f"{type(refiner).__name__} needs the frames; the caller passed none.")
                refiner.observe(self.frame_id, track_results, frame)
        self.frame_id += 1

    def reset_state(self) -> None:
        self.state = list()
        self.frame_id = 0
        for refiner in self.refiners:
            if hasattr(refiner, "reset"):
                refiner.reset()


def track_frame(frame_id: int, tlwhs, ids, scores) -> Dict[str, Any]:
    """One frame of the tracker state; boxes are tlwh in image pixels."""
    return {
        "frame_id": frame_id,
        "track_ids": [int(i) for i in ids],
        "track_scores": [float(s) for s in scores],
        "track_boxes": np.asarray(tlwhs, dtype=np.float32).reshape(-1, 4),
    }


def detections_xyxy_conf(frame_dets) -> np.ndarray:
    """One frame's detector dicts as (N, 5) [x1, y1, x2, y2, conf] in the detector's coordinate space."""
    if not frame_dets:
        # np.array([]) of an empty list comes out 1-D and breaks the hstack below
        return np.empty((0, 5), dtype=np.float64)
    # float64 like the arrays BYTETracker got before (float32 boxes promoted by the Python-float scores)
    boxes = np.array(
        [np.asarray(d["xyxy"]).reshape(4) for d in frame_dets], dtype=np.float64
    )
    scores = np.array([d["conf"] for d in frame_dets], dtype=np.float64)
    return np.hstack([boxes, scores[:, np.newaxis]])


def track_embeddings(features: Dict[int, List[np.ndarray]]) -> Dict[int, Tuple[np.ndarray, int]]:
    """Per track: the median of its float16-rounded, L2-normalised box embeddings (zero ones left out),
    renormalised, and the number of boxes used."""
    out = {}
    for tid, feats in features.items():
        if not len(feats):
            continue
        X = np.stack([np.asarray(f).reshape(-1) for f in feats]).astype(np.float16).astype(np.float32)
        norm = np.linalg.norm(X, axis=1)
        ok = norm >= 1e-6
        if ok.any():
            agg = np.median(X[ok] / norm[ok, None], axis=0).astype(np.float32)
            out[int(tid)] = (agg / (np.linalg.norm(agg) + 1e-12), int(ok.sum()))
    return out
