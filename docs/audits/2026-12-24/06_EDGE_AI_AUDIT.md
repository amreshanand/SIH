# 06 — EDGE AI AUDIT

- **Location:** `edge/` (`edge/main.py` = 1,190 LOC)
- **Runtime Environment:** Python `3.12.16`, PyTorch `2.16.0` (**Apple M4 MPS: `True`**), Ultralytics `8.4.254`, OpenCV `4.11.0.86`, NumPy `1.26.4`, Pillow `10.4.0`, `psutil` `7.2.2`

## Verification Executed (`2026-12-24`)

| Check | Result | Exit Code |
|---|---|---|
| Full Edge `pytest edge/tests/` (11 files) | **`100 passed, 2 failed`** (`4.34s`) | `1` |
| Edge Ruff (CI core rules) | **`All checks passed!`** | `0` |
| Live MPS video smoke (`rad_pothole_dashcam.mp4`, 10 frames, `models/yolov8n.pt`) | **`94` real dets, `21.7 ms` warm (`46.2 FPS`)**, cold `9,144.4 ms`, RSS `237.3 → 593.9 MB` (`+356.7 MB`) | `0` |

### Exact 2 Edge Test Failures
- `edge/tests/test_classification_v2.py:30`: `assert adapter.is_available` → `False` (missing `models/classification/artifacts/v2/road_issue_classifier_v2.pt`).
- `edge/tests/test_classification_v3.py:28`: `assert v2.is_available` → `False` (same absent V2 `.pt` artifact).
- **Root cause:** Honest assertion failures — **zero code regressions** in any Phase 2/3 modules.

## Verified Phase 2 & Phase 3 Caller Path Audit (`edge/main.py`)

Direct inspection of `edge/main.py:140–175` and `515–652` **confirms**:
1. `ContainmentSuppressor` (`edge/validation/containment_suppressor.py`) is wired pre-tracking on defects only, gated by `settings.nested_suppression_enabled` (default **`False`**).
2. `TemporalValidator` is instantiated with `mode=settings.temporal_validator_mode` (default **`"legacy_frames"`**), plus `min_track_age_seconds` & `max_frame_gap_seconds`.
3. `ConfidenceFusionEngine` is instantiated with `mode=settings.confidence_fusion_mode` (default **`"legacy_frames"`**), saturation constants (`1.0s`, `1/3s`), and unchanged thresholds (`60.0 / 80.0`).
4. **Callers pass elapsed-time metadata accurately:** `edge/main.py:611–621` passes `track_age_seconds=cand.track_age_seconds` and `consecutive_duration_seconds=getattr(cand, "consecutive_duration_seconds", None)` into `FusionFactors`, calls `self.confidence_fusion.evaluate(factors)`, drops `REJECT (< 60.0)`, and attaches `fusion_mode`, `temporal_mode`, `disappearance_gaps`, `fused_score`, `road_overlap_ratio` to `event.metadata`.
5. **`_safe_clamp()` in `confidence_fusion.py`** prevents the Python `NaN -> 1.0` bug.
6. **Production defaults remain unchanged** (`legacy_frames`, `60/80`, `nested_suppression_enabled=False`, `models/road_damage.pt` absent).

## Key Edge Findings

1. **`models/road_damage.pt` absent → scary traceback on boot (`yoloframe.py:81`):** Even though `availability()` knows `road_damage_weights_present=False`, calling `predict()` logs a full `FileNotFoundError` Python traceback.
2. **Global `torch.load` monkeypatch (`yoloframe.py:72–77`):** Forces `weights_only=False` for Ultralytics compatibility — **security risk** if untrusted `.pt` files are ever loaded.
3. **`ByteTrack` fallback active:** `byte_tracker` package is not installed; logs `ByteTrack not available — using IoU matcher (IDs still persist)`.
4. **OCR disabled & config mismatch:** `.env` sets `OCR_ENABLED=false` and `OCR_PROVIDER=easyocr`, while `edge/requirements-ml.txt` comments out both `paddleocr` and `easyocr`. No dedicated license-plate bbox detector exists prior to OCR.
5. **Heuristics still uncalibrated:** Pedestrian risk (`max_px = min(100, 0.16*w)`), rash driving (2D pixel velocity spike), and road segmentation (HSV + static trapezoid) are uncalibrated against physical meters/homography.
6. **Single-camera loop & missing hazards:** No concurrent multi-RTSP workers; zero models for missing dividers, zebra crossings, waterlogging, hit-and-run, cabin crowd, or illegal dumping.
7. **Live `s005` Edge event burst:** Live `BUS-001` run generated 36 `PEDESTRIAN_RISK`/`RASH_DRIVING` incidents in ~30 seconds — cooldown/sensitivity tuning needed before demos.
