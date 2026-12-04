import logging
from utils.model_paths import checked_model_path
import torch
import numpy as np
from PIL import Image
from typing import Any, Dict


@staticmethod
def xyxy_to_xywh(xyxy):
    xyxy = np.asarray(xyxy)
    if xyxy.ndim == 1:
        x1, y1, x2, y2 = xyxy
        return np.array([(x1 + x2) * 0.5, (y1 + y2) * 0.5, x2 - x1, y2 - y1], dtype=xyxy.dtype)
    x1, y1, x2, y2 = xyxy[:, 0], xyxy[:, 1], xyxy[:, 2], xyxy[:, 3]
    return np.stack(((x1 + x2) * 0.5, (y1 + y2) * 0.5, x2 - x1, y2 - y1), axis=-1)

class RFDetr():

    def __init__(
        self, 
        model_path: str,
        image_size: tuple[int, int],
        detector_params: Dict [Any, Any],
        **kwargs
    ):
        from rfdetr import RFDETRLarge
        
        self.device = "cuda" if torch.cuda.is_available() else "cpu"
        self.state = list()
        self.img_id = 0
        
        self.detector_params = detector_params
    
        # raw class ids of the checkpoint (COCO category ids for the COCO model, 0 for a single-class fine-tune)
        self.classes = detector_params.get('classes', [])
        self.classes_to_detect = list(dict.fromkeys(int(c) for c in self.classes))
        self.num_classes = len(self.classes_to_detect)
        if self.num_classes == 0:
            raise RuntimeError("Expected at least 1 class to detect, please check the 'classes' args.")
        
        self.min_confidence = detector_params.get('conf', 0.25)
        self.resolution = detector_params.get('resolution', 672)
        self.max_det = detector_params.get('max_det', 100)
        
        pretrain_weights = None
        self.checkpoint = detector_params.get("checkpoint", None)
        if self.checkpoint is not None and (
            str(self.checkpoint).strip().lower() not in {"", "none", "null"}):
                pretrain_weights = checked_model_path(self.checkpoint)
        self.model = RFDETRLarge(
            device=self.device,
            pretrain_weights=pretrain_weights,
            resolution=self.resolution,
        )
        self.model.model.model.to(self.device)
        self.model.model.model.eval()

        logging.info(f"Model loaded successfully from checkpoint '{self.checkpoint}' (resolution={self.model.model.resolution})...")
        try:
            self.model.optimize_for_inference(
                compile=False,
                batch_size=detector_params.get("batch_size", 1),
                dtype=torch.float16 if (self.device.startswith("cuda") and detector_params.get("fp16", True)) else torch.float32,
            )
        except Exception:
            logging.warning("RF-DETR optimize_for_inference failed; continuing without optimized model.", exc_info=True)

    def _ensure_batched_hwc(self, frames):
        if not isinstance(frames, np.ndarray):
            raise TypeError(f"Unsupported frame type: {type(frames)}")
        if frames.ndim == 3:  # HWC
            frames = np.expand_dims(frames, axis=0)
        if frames.ndim != 4:
            raise RuntimeError(f"Expected (H,W,C) or (N,H,W,C), got {tuple(frames.shape)}")
        if frames.shape[-1] != 3:
            raise RuntimeError(f"Expected RGB NHWC input with 3 channels, got {tuple(frames.shape)}")
        return np.ascontiguousarray(frames)

    @torch.no_grad()
    def preprocess(self, inputs, **kwargs) -> Dict[Any, Any]:
        frames = inputs['frame'] # expected shape (N, C, H, W)
        frames = self._ensure_batched_hwc(frames)
        n, self.h, self.w, _ = frames.shape
        self.det_shape = (self.h, self.w)
        self.frame_shape = (self.h, self.w)  # predict() returns boxes in frame pixels
        pil_images = []  # NOTE: RF-DETR expects PIL image format (H,W,C)
        for frame in frames:
            # permuted_img = frame.transpose(1, 2, 0)
            pil_images.append(Image.fromarray(frame))

        return {
            "inputs": pil_images,
            "shape": (self.h, self.w),
        }

    @torch.no_grad()
    def run_inference(self, inputs):
        pil_images = inputs['inputs']
        batch_results = []
        
        for image in pil_images:
            results = self.model.predict(image, threshold=self.min_confidence)
            
            bbox_list = []
            for box, score, class_id in zip(results.xyxy, results.confidence, results.class_id):  
                # NOTE: class filtering
                if len(self.classes_to_detect) >= 1:
                    if int(class_id) not in self.classes_to_detect:
                        continue
                bbox_dict = dict(
                    xyxy=box,
                    xywh=xyxy_to_xywh(box),
                    cls_id=int(class_id),
                    conf=float(score)
                )
                bbox_list.append(bbox_dict)
            self.state.append(bbox_list)
            batch_results.append(bbox_list)
            self.img_id += 1
            
        return batch_results