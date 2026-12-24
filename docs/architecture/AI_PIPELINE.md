# AI & Computer Vision Pipeline

> **Purpose:** Technical walkthrough of the actual Edge AI pipeline implemented in `edge/` and its current validation behavior.  
> **Last Verified:** `2026-12-24`

## 1. Active Pipeline Stages (`edge/main.py`)
1. **Optional Stabilization (`edge/camera/stabilizer.py`)** — Phase-correlation frame smoothing (`stabilization_enabled`).
2. **Object Detection (`edge/inference/yoloframe.py`)** — Dual-model `FrameInferenceEngine`:
   - **Vehicle & Person:** `models/yolov8n.pt` (COCO pretrained, Apple M4 MPS **`21.7 ms` warm / `46.2 FPS`** incl. tracking + mask).
   - **Road Damage:** `models/road_damage.pt` (**absent / unpromoted** → reports `DEGRADED`).
   - *Security caveat (`AUD-007`):* `yoloframe.py:72–77` patches `torch.load` with `weights_only=False` for Ultralytics compatibility.
3. **Nested Defect Suppression (`edge/validation/containment_suppressor.py`)** — Class-scoped IoS/IoU suppression (`nested_suppression_enabled=False` by default).
4. **Multi-Object Tracking (`edge/tracking/bytetrack_engine.py`)** — Supports `byte_tracker`; falls back cleanly to class-aware IoU matcher (`byte_tracker` uninstalled locally).
5. **Road Mask & Area Filter (`edge/segmentation/road_segmenter.py`, `area_validator.py`)** — Heuristic perspective trapezoid (`horizon_y=0.48*h`) + HSV asphalt threshold (`enable_seg_model=False`).
6. **Temporal Validation (`edge/validation/temporal_validator.py`)** — Default `mode="legacy_frames"`; opt-in `mode="time_aware"` adds `consecutive_duration_seconds` so FPS differences (12 vs 30 FPS) don't penalize valid tracks.
7. **Confidence Fusion (`edge/validation/confidence_fusion.py`)** — Heuristic weighted sum `[0, 100]`:
   `S = 100 × (0.40·yolo + 0.20·track + 0.15·temporal + 0.10·road + 0.05·gps + 0.10·history)`
   - Gates (unchanged): `< 60 REJECT` | `60–79.99 HUMAN_REVIEW` | `>= 80 CONFIRMED_ISSUE`.
   - `mode="legacy_frames"` default; opt-in `mode="time_aware"` uses elapsed `track_age_seconds` & `consecutive_duration_seconds` (verified wired in `edge/main.py:611–621`).
   - `_safe_clamp()` prevents Python `NaN → 1.0`.
8. **OCR (`edge/ocr/provider.py`)** — Wrapper for PaddleOCR / EasyOCR; **disabled (`OCR_ENABLED=false`)** and lacks a preceding plate bbox detector.

## 2. Disconnected Offline Research
- MobileNetV3 auxiliary classifiers (`V1–V4`) under `models/classification/` have **0 imports** in `edge/main.py` and **0 `.pt` weights** on disk.
- See [`../ai-ml/MODEL_INVENTORY.md`](../ai-ml/MODEL_INVENTORY.md) and [`../ai-ml/EXPERIMENTS.md`](../ai-ml/EXPERIMENTS.md).
