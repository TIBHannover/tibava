from utils.model_paths import checked_model_path
import torch
import torch.nn.functional as F
import numpy as np
from typing import Any, Dict


class YoloUltralytics():
    def __init__(
        self, 
        model_path: str,
        image_size: tuple[int, int],
        detector_params: Dict [Any, Any],
        device: str = "cuda",
        **kwargs
    ):
        from ultralytics import YOLO
        
        self.device = device if (device != "cuda" or torch.cuda.is_available()) else "cpu"
        
        self.state = []
        self.img_id = 0

        self.detector_params = detector_params

        self.classes = self.detector_params.get('classes', [])
        self.num_classes = len(self.classes)
        if self.num_classes == 0:
            raise RuntimeError("Expected at least 1 class to detect, please check the 'classes' args.")

        self.checkpoint = checked_model_path(detector_params.get("checkpoint"))
        self.model = YOLO(self.checkpoint)
        self.model.to(self.device)
        
        self.batch_size = detector_params.get('batch_size', 1)
        # `half` is the Ultralytics name (backend presets, UI); `fp16` as for the other detectors. CUDA only.
        half = detector_params.get("half", detector_params.get("fp16", True))
        self.use_fp16 = bool(half and self.device.startswith("cuda"))
        self.conf = detector_params.get("conf", 0.25)
        self.iou = detector_params.get("iou", 0.7)
        self.max_det = detector_params.get("max_det", 300)
        self.rect = detector_params.get("rect", True)
        self.verbose = detector_params.get("verbose", False)
        # No cast of self.model here: Ultralytics builds its predictor on the first call and casts the network to
        # the precision of that call's `quantize` argument, which would undo it (run_inference passes it).

    def _ensure_batched_hwc(self, frames):
        if isinstance(frames, np.ndarray):
            frames = torch.from_numpy(frames)
        elif not isinstance(frames, torch.Tensor):
            raise TypeError(f"Unsupported frame type: {type(frames)}")

        if frames.ndim == 3:  # HWC
            frames = frames.unsqueeze(0)
        if frames.ndim != 4:
            raise RuntimeError(f"Expected (H,W,C) or (N,H,W,C), got {tuple(frames.shape)}")
        if frames.shape[-1] != 3:
            raise RuntimeError(f"Expected RGB NHWC input with 3 channels, got {tuple(frames.shape)}")

        return frames.contiguous()

    def _move_to_device(self, x: torch.Tensor) -> torch.Tensor:
        if x.device.type == "cpu" and self.device.startswith("cuda"):
            x = x.pin_memory().to(self.device, non_blocking=True)
        else:
            x = x.to(self.device)
        return x

    @torch.no_grad()
    def preprocess(self, inputs, **kwargs):
        frames = self._ensure_batched_hwc(inputs["frame"])   # NHWC
        n, h, w, c = frames.shape
        self.orig_h, self.orig_w = int(h), int(w)

        x = frames.permute(0, 3, 1, 2).contiguous()     # NCHW

        if x.dtype == torch.uint8:
            x = x.float().div_(255.0)
        else:
            x = x.float()
            if x.max() > 1.0:
                x = x.div_(255.0)

        x = self._move_to_device(x)

        if self.use_fp16:
            x = x.half()

        imgsz = self.detector_params.get("imgsz", None)
        if imgsz is None:
            target_h, target_w = self.orig_h, self.orig_w
        elif isinstance(imgsz, int):
            target_h, target_w = imgsz, imgsz
        else:
            target_h, target_w = int(imgsz[0]), int(imgsz[1])

        if self.rect:
            pad_h = (32 - self.orig_h % 32) % 32
            pad_w = (32 - self.orig_w % 32) % 32
            if pad_h or pad_w:
                x = F.pad(x, (0, pad_w, 0, pad_h), mode="constant", value=114.0 / 255.0)
            self.h = self.orig_h + pad_h
            self.w = self.orig_w + pad_w
            infer_shape = (self.orig_h + pad_h, self.orig_w + pad_w)
        else:
            if (x.shape[-2], x.shape[-1]) != (target_h, target_w):
                x = F.interpolate(x, size=(target_h, target_w), mode="bilinear", align_corners=False)
            self.h = target_h
            self.w = target_w
            infer_shape = (target_h, target_w)
        self.det_shape = infer_shape
        # NOTE: boxes are reported in frame pixels (detector contract). Padding (rect) adds
        # rows / columns at the bottom / right only, so it needs no correction; a resize to imgsz does.
        self.frame_shape = (self.orig_h, self.orig_w)
        self._box_scale = None if self.rect else np.array(
            [self.orig_w / target_w, self.orig_h / target_h] * 2, dtype=np.float32)
        
        return {
            "inputs": x,
            "orig_shape": (self.orig_h, self.orig_w),
            "infer_shape": infer_shape,
        }

    @torch.no_grad()
    def run_inference(self, inputs):
        images = inputs["inputs"]

        results = self.model(
            images,
            batch=self.batch_size,
            conf=self.conf,
            iou=self.iou,
            max_det=self.max_det,
            verbose=self.verbose,
            quantize=16 if self.use_fp16 else None,  # FP16 / FP32 (Ultralytics >= 8.4; replaces `half`)
        )

        for r in results:
            if r.boxes is None or len(r.boxes) == 0:
                self.state.append([])
                self.img_id += 1
                continue

            boxes = r.boxes
            xyxy = boxes.xyxy.detach().cpu().numpy()
            xywh = boxes.xywh.detach().cpu().numpy()
            conf = boxes.conf.detach().cpu().numpy()
            cls = boxes.cls.detach().cpu().numpy().astype(np.int32)
            if self._box_scale is not None:
                xyxy = xyxy * self._box_scale
                xywh = xywh * self._box_scale

            # NOTE: one state entry per frame (it used to be one per detection, which broke the frame <-> time
            # alignment of every run with more or less than one detection in a frame)
            bbox_list = [
                {
                    "xyxy": xyxy[i],
                    "xywh": xywh[i],
                    "cls_id": int(cls[i]),
                    "conf": float(conf[i]),
                }
                for i in range(len(xyxy))
                if int(cls[i]) in self.classes
            ]
            self.state.append(bbox_list)
            self.img_id += 1

        return results