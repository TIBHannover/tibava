"""Exercise two calls on one ObjectTracker without Ray, CUDA or external services."""

import importlib
import json
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from pathlib import Path
from threading import Event
from types import ModuleType, SimpleNamespace
from unittest.mock import patch


class PluginStub:
    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__()

    def update_callbacks(self, callbacks, **kwargs):
        pass


class ObjectTrackerConcurrencyTest(unittest.TestCase):
    def test_overlapping_calls_keep_their_own_detector_and_tracker(self):
        plugins = Path(__file__).parents[2] / "inference_ray/src/inference_ray/plugins"
        first_in_frame, second_in_decoder, release_second = Event(), Event(), Event()
        processed = []

        class Decoder:
            def __init__(self, _file, *, fps, extension, ref_id):
                self.id = ref_id
                self._size = (ref_id, ref_id * 2)
                if ref_id == 2:
                    second_in_decoder.set()
                    if not release_second.wait(5):
                        raise TimeoutError("First call did not finish")

            def __len__(self):
                return 1

            def __iter__(self):
                yield {"frame": self.id}

        class Detector:
            def __init__(self, *, image_size, **kwargs):
                self.frame_shape = image_size
                self.state = []

            def preprocess(self, frame):
                return frame

            def run_inference(self, frame):
                if frame["frame"] == 1:
                    first_in_frame.set()
                    if not second_in_decoder.wait(5):
                        raise TimeoutError("Second call did not overlap")
                self.state.append([])

        class Tracker:
            def __init__(self, *, tracker_params, device):
                self.state = []
                self.frame_rate = tracker_params["frame_rate"]

            def process(self, data):
                processed.append((self.frame_rate, data["frames"][0], data["image_shape"]))

            def finalize(self):
                pass

        package = ModuleType("_sportvid_tracker_test")
        package.__path__ = [str(plugins)]
        tracker = ModuleType(f"{package.__name__}.tracker")
        tracker.__path__ = [str(plugins / "tracker")]
        tracker.ByteTrack = tracker.DeepEIoU = tracker.BallTracker = Tracker
        tracker.TrackClassMapper = lambda: SimpleNamespace(map_tracks_to_detections=lambda **kwargs: {})
        modules = {
            package.__name__: package,
            tracker.__name__: tracker,
            f"{tracker.__name__}.camera_motion": SimpleNamespace(CameraMotionEstimator=object),
            f"{package.__name__}.detector": SimpleNamespace(
                YoloX=Detector, YoloUltralytics=Detector, RFDetr=Detector,
                SliceConfig=SimpleNamespace(from_cfg=lambda _: None), SlicedDetector=object,
            ),
            "inference_ray.plugin": SimpleNamespace(
                AnalyserPlugin=PluginStub,
                AnalyserPluginManager=SimpleNamespace(export=lambda _: lambda cls: cls),
            ),
            "data": SimpleNamespace(
                Data=object, DataManager=object, VideoData=object, BboxesData=object,
                compute_bboxes_meta=lambda _: dict(player_ids=[], ref_ids=[], ball_ids=[]),
            ),
            "utils": SimpleNamespace(VideoDecoder=Decoder),
            "numpy": SimpleNamespace(ndarray=object),
        }

        with patch.dict(sys.modules, modules):
            plugin_module = importlib.import_module(f"{package.__name__}.object_tracker")
            plugin = object.__new__(plugin_module.ObjectTracker)

            def call(number):
                video = SimpleNamespace(id=number, ext="mp4", open_video=lambda: nullcontext(None))
                manager = SimpleNamespace(create_data=lambda _: nullcontext(SimpleNamespace()))
                tracker_params = {}
                result = plugin.call(
                    {"video": nullcontext(video)}, manager,
                    {
                        "fps": number * 10, "tracker": "bytetrack", "tracker_params": tracker_params,
                        "detector": "yolox", "detector_params": {
                            "batch_size": 1, "model_path": "fake", "output_class_mapping": {},
                        },
                    },
                )
                self.assertEqual(tracker_params, {})
                return result

            with ThreadPoolExecutor(max_workers=2) as executor:
                first = executor.submit(call, 1)
                try:
                    self.assertTrue(first_in_frame.wait(5))
                    second = executor.submit(call, 2)
                    result_one = first.result(timeout=6)
                finally:
                    release_second.set()
                result_two = second.result(timeout=6)

        self.assertEqual(processed, [(10, 1, (1, 2)), (20, 2, (2, 4))])
        for number, result in enumerate((result_one, result_two), 1):
            meta = json.loads(result["tracklets"].meta_data)
            self.assertEqual(meta["video"], {"fps": number * 10, "h": number, "w": number * 2})
