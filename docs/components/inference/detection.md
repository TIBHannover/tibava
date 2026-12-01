# Detection (`inference_ray/plugins/detector/`)

The detector wrappers used by `object_tracker`: YOLOX, YOLO (Ultralytics), RF-DETR, and SAHI-style slicing around any of them. Code: `inference_ray/src/inference_ray/plugins/detector/`.

## Sliced inference

`slicing.py`: SAHI-style sliced inference (Akyon et al., "Slicing Aided Hyper Inference and Fine-tuning for Small Object Detection", https://arxiv.org/abs/2202.06934), independent of the detector backend.

A frame is cut into overlapping tiles. Each tile runs through the backend's own `preprocess` / `run_inference`, so a tile of about the model's input size is detected at (close to) native resolution, instead of the whole frame being shrunk to it (RF-DETR-L at 560 px turns a 13 px ball of a 1920 px frame into ~4 px). Tile boxes are shifted back into frame pixels, optionally joined by a whole-frame pass (`full_frame`) that keeps large objects intact, and merged across tiles.

`SlicedDetector` wraps any detector wrapper of this package (YoloX, YoloUltralytics, RFDetr) behind the same interface (`detector_params.sahi`): `preprocess` / `run_inference` append one list of detections per frame to `state`, boxes in frame pixels (`frame_shape`).

Two options target objects larger than the tile overlap allows to be cut cleanly, such as players:

- `tiles` runs only some tiles of the grid (e.g. the top row, where a fixed side camera sees the far half of the pitch);
- `drop_border_px` drops the partial box of an object cut by an inner tile border before the merge (`at_inner_border`). Backends clip boxes to their input, so such a box ends on the border itself.

Tiles that overlap by more than an object's size show it whole in a neighbouring tile or in the whole-frame pass.

### Tile grid

`slice_grid`: all tiles have the same size, min(slice_size, image size) per axis, so they stack into one batch.

`_starts`: as many tiles per axis as SAHI uses for this overlap, spread evenly from border to border. SAHI instead steps by the nominal stride and shifts the last tile back onto the border, which can leave the last two tiles almost on top of each other (1920 px at 560 / 0.2: offsets 1344 and 1360); here `overlap` is a lower bound and the surplus is shared by all neighbours.

### Merging

`merge_detections`: a box cut by a tile border overlaps the full box mostly by its own area, hence the IoS (intersection over smaller) default. With NMM the group becomes the union of its boxes (the uncut extent), with the top box's score and class; with NMS only the top box is kept.

## YOLOX

`yolox.py`, class `YoloX`: YOLOX detector wrapper (https://github.com/Megvii-BaseDetection/YOLOX). Any YOLOX checkpoint loads: the architecture (depth, width, number of classes) and the input convention (`input_format`) are read from it. `model_path` (an exp name, e.g. `yolox-x`) picks the model family.

Outputs are decoded on the device by the module's own `_decode_outputs`, since YOLOX's `head.decode_outputs()` does not run on CUDA.

### YOLOX input conventions

`yolox_input.py`:

| Convention | Input | Checkpoints |
|---|---|---|
| `legacy` | RGB, /255, ImageNet mean/std | YOLOX 0.0.1 release, ByteTrack / MixSort / SportsMOT weights |
| `bgr255` | BGR, 0-255 | YOLOX 0.1.1rc0 release, the SoccerNet fine-tunes |

A checkpoint fed the other convention does not fail: it yields hundreds of low-score boxes per frame. The convention a checkpoint was trained with can be read from its stem BatchNorm: `running_var` holds the variance of the stem conv output on the training data, ~(255 · std)² ≈ 3400× larger for 0-255 input (`input_format`). A legacy checkpoint can be converted by folding the normalisation into the stem conv and BatchNorm; such a converter tags it `input_format: bgr255`, and the tag takes precedence.

The architecture is read from the state dict as well (`architecture`): the stem width, the number of CSP blocks in `dark2` (depth) and the classifier's output channels (number of classes).

## Open TODOs

- `rfdetr.py` › `RFDetr.__init__`: instantiate the model from the `model_path` string instead of always `RFDETRLarge` (part of "several checkpoints per detector, chosen by name", ADR 0004).
