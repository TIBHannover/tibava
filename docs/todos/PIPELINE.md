## Pipeline Overview

> Code-level TODOs for the existing stage 2–4 plugins (calibration, detection/tracking, ReID/team assignment) are tracked in [INFERENCE.md](INFERENCE.md). This file holds the research roadmap.

The target domain is amateur sports video (initially soccer/football) with the goal to enable robust game-state reconstruction under domain shift, starting with static camera footage and expanding to dynamic (moving/panning) cameras.

Five sequential stages:

1. **Ingestion & preprocessing** -> quality checks, motion routing
2. **Camera calibration** -> pitch line & homography estimation
3. **Detection & tracking** -> players, ball, referees, crowd
4. **ReID & team assignment** -> identity + team clustering
5. **Game state reconstruction** -> possession, events, minimap

## Design Targets

Every module below is a response to one of these constraints:

- Variable/low resolution, compression artifacts, rolling-shutter, motion blur
- Inconsistent lighting (outdoor sun/shadow, gym fluorescents, dusk games)
- Handheld shake even in "static" setups; partial pitch visibility (sideline phone/tripod rarely sees the full field)
- No calibration metadata, no multi-camera redundancy, single viewpoint only
- Jerseys without numbers, mismatched kits, non-standard colors, spectators in similar colors near the touchline
- Variable frame rate and occasional drops

Training data (SoccerNet, SportsMOT, broadcast-style datasets) looks nothing like this so we are encountering a domain shift problem for SportVid. The architecture needs to treat "amateur video" as a first-class domain, not an edge case of broadcast video.

## Design Principles

Treating domain shift as a system property is designed into every stage.

1. **Confidence propagation**: every stage outputs not just a value but a confidence, so low-quality segments degrade visibly instead of silently producing wrong "high confidence" answers.
2. **Active learning loop**: route low-confidence production outputs into a review queue. This becomes the amateur-domain labeling pipeline for free. Users generate exactly the training distribution needed, without a separate data-collection effort.
3. **Test-time adaptation**: for detectors, recalibrating batch-norm statistics per-video (or per-domain-cluster) can meaningfully close the domain gap without full retraining.
4. **Modular fallback design**: the throughline for the whole pipelin ... pitch calibration fails → pixel-space state; ReID confidence low → don't force an ID, keep the track unresolved; team clustering ambiguous → hold assignment rather than guess. A pipeline that fails loudly per-module is far easier to trust and debug than one that always produces an answer.

## Stage 1: Ingestion & Preprocessing

**Main objective:** This characterizes the footage before anything else touches it, so downstream stages can adapt.

- [ ] **Quality assessment module**: per-clip (or per-shot) scoring for blur, exposure, resolution, and estimated camera motion magnitude. This score attaches to every downstream output as a confidence multiplier: a detection from a blurry, underexposed clip should never carry the same weight as one from a clean tripod shot.
- [ ] **Gather useful information that can be used as prior in subsequent phases**: E.g. camera properties
- [x] **Camera motion classifier**: static vs. panning/zooming, computed via sparse optical flow or frame-differencing over a short window. This is the routing decision and it determines whether Stage 2 does one-time calibration or continuous calibration.
- [ ] **Normalization**: resolution/aspect standardization, denoising, deinterlacing if needed. Keep original resolution metadata but don't upsample blindly because it might hurt small-object (ball) detection.

## Stage 2: Camera Calibration (Pitch Localization)

Highest-leverage stage for amateur video: a lot of downstream value (minimap positions, tactical stats, possession geometry) depends on it, and it's where domain shift has the most impact --> amateur shots often don't show the full pitch.

### Static Camera (Phase 1)

- [ ] Detect pitch keypoints/lines/polylines via semantic segmentation or keypoint-regression, then solve homography via DLT + RANSAC for robustness to a partial/noisy keypoint set.
- [ ] Compute calibration over the whole video and aggregate keypoint / line detections across a window of frames and take a robust RANSAC-weighted estimate than to trust a single frame
- [ ] **Critical for amateur video**: design the keypoint model for partial pitch visibility from the start. Train with heavy synthetic cropping/occlusion augmentation so the model learns to calibrate off however few lines are visible.
- [ ] **Fallback mode**: if too few keypoints are detected to solve a stable homography, degrade gracefully to **pixel-space game state** (relative positions, no absolute pitch coordinates) and flag the segment as "uncalibrated," rather than failing outright.

### Dynamic Camera (Phase 2)

- Per-frame or per-shot-segment homography rather than one fixed calibration. Two complementary approaches, best combined:
  1. **Frame-to-frame camera motion tracking** via sparse feature tracking (ORB/SIFT) or optical flow, propagating the homography incrementally — cheap and smooth, but drifts over time.
  2. **Periodic re-anchoring** using the Stage 2 line/keypoint detector run every N frames to correct drift.
- Essentially a lightweight visual-odometry problem constrained to a planar pitch — homography chaining with periodic correction is usually sufficient; full SfM is not needed.

## Stage 3: Detection & Tracking (Players, Ball, Referees)

Domain-shift-specific additions to the existing detection/tracking setup:

- [ ] **Augmentation as domain simulation**: specific augmentation that mimics amateur artifacts -> motion blur kernels, JPEG/H.264 compression artifacts, exposure/white-balance jitter, lens distortion, synthetic camera shake. Simply applying generic mosaic/mixup/hsv augmentation is not enough.
- [ ] Use a **mixed-domain training corpus** or **sequential training** approach with a modest amount of in-domain data
- [ ] Leverage unlabeled data by **semi-supervised domain adaptation**: pseudo-label unlabeled amateur clips with the current model (teacher), filter by confidence, retrain (student)

## Stage 4: ReID & Team Assignment

Domain-shift-relevant refinements to the existing approach:

- The EMA-prototype-gallery ReID approach is reasonable, but amateur video's low resolution and inconsistent lighting hurt appearance embeddings more than they hurt detection. Consider a **quality-gated update rule**: only update gallery prototypes from high-confidence, well-lit, non-blurred crops (using the Stage 1 quality score), so the gallery doesn't get poisoned by embeddings from bad frames.
- Team-assignment k-Means on color is inherently domain-fragile (lighting shifts hue/saturation). The Koshkina et al. contrastive approach (previously flagged as SOTA) is a good fit here specifically because it learns color + spatial features jointly and adapts fast per-video (single-frame burn-in) rather than depending on a fixed color model — that per-video adaptation is exactly what's needed against a domain where every match has different kits and lighting.

## Stage 5: Game State Reconstruction

- [x] Tactical minimap
- [ ] Trajectory analysis
  - [ ] Event inference

Every output record should carry a **confidence/provenance trail** back through quality score → calibration confidence → detection confidence, so downstream consumers (and the QA loop) can distinguish a solid game state from a shaky one rather than treating everything as equally trustworthy.
