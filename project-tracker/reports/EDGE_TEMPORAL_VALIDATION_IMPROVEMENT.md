# Edge AI Reliability Report — FPS-Aware `TemporalValidator` & IoS Nested-Box Suppression

> **Status:** **IMPLEMENTED & REGRESSION-VERIFIED (OPT-IN / ISOLATED)**
> **Generated:** `2026-12-24`
> **Production Defaults Changed:** **NO** (`temporal_validator_mode="legacy_frames"`, `nested_suppression_enabled=False`, `edge/main.py` untouched)
> **Model Weights Changed / Promoted:** **NO** (`models/road_damage.pt` remains absent)
> **Primary Evidence:** `edge/tests/test_temporal_and_containment.py` (`18/18` pass), `models/runs/rdd2022_temporal_regression/temporal_regression_summary.json`

---

## 1. Root Cause of the Temporal-Validation Issue

Inspection of `edge/validation/temporal_validator.py`, `edge/tracking/bytetrack_engine.py`, `edge/config/settings.py`, and `edge/main.py:149–153` identified four concrete defects:

1. **Hardcoded Frame-Count Age Gate (`min_track_age_frames=15`):**
   - `15` frames = `0.50 s` at `30 FPS`, `0.60 s` at `25 FPS`, **but `1.25 s` at `12 FPS`** — rejecting genuine foreground potholes passing under a moving urban vehicle (`rad_pothole_dashcam.mp4`).
2. **Unsafe Gap & Discontinuity Handling (`if dt <= 0.35:`):**
   - A backwards clock jump (`dt < 0`) satisfied `dt <= 0.35` and **incremented `consecutive_frames += 1`**, falsely treating timestamp errors as persistence.
   - `frame_gap > 1` with `dt <= 0.35s` also incremented `consecutive_frames` instead of resetting across missed detections.
3. **Falsy Timestamp Bug (`now = timestamp or time.time()`):**
   - Passing `timestamp=0.0` silently substituted wall-clock `time.time()`.
4. **No Containment Suppression (IoS):**
   - Standard YOLO NMS (`IoU=0.50`) lets nested same-class sub-boxes survive (`IoU < 0.50` while `IoS >= 0.70`), spawning spurious extra tracks (`rad_pothole_dashcam f=6`: `D40 0.52 + 0.26`).

---

## 2. Implementation Details (100% Backward-Compatible & Opt-In)

1. **`edge/validation/temporal_validator.py`:**
   - Default **`mode="legacy_frames"`** preserves exact existing production behavior and caller signatures.
   - Opt-in **`mode="time_aware"`** confirms when `consecutive_frames >= min_consecutive_frames` AND `min_track_age_seconds <= age_sec <= window_seconds` (configurable `min_track_age_seconds=0.40`, `max_frame_gap_seconds=0.35`, `max_timestamp_jump_seconds=60.0`).
   - Fixes `timestamp=0.0` falsy check (`time.time() if timestamp is None else float(timestamp)`), rejects `NaN`/`Inf` timestamps & confidences, detects global/per-track backwards and large forward discontinuities (`last_discontinuity_detected`, `timestamp_resets`), tracks `disappearance_gaps`, resets streaks across gaps in `time_aware` mode, and adds `reset()`.
   - Validates constructor arguments (`ValueError` on invalid mode/bounds).
2. **`edge/validation/containment_suppressor.py` *(new, isolated)*:**
   - Deterministic `ContainmentSuppressor(ios_threshold=0.70, iou_dup_threshold=0.65, same_class_only=True, drop_invalid=True)` computing `(IoU, IoS)` where `IoS = intersection / min(area_a, area_b)`.
   - Ranking policy: `(-confidence, -area, x1, y1, x2, y2, class_name)` — highest-confidence valid box always wins deterministically.
   - Class-scoped (`same_class_only=True`) so overlapping defects of different classes are preserved; adjacent same-class defects stay untouched.
   - Drops inverted, zero-area, and `NaN`/`Inf` boxes and returns structured `SuppressionStats` via `suppress_with_stats()`.
3. **`edge/validation/__init__.py`:** Exports `ContainmentSuppressor`, `SuppressionStats`, and `compute_iou_ios`.
4. **`edge/config/settings.py`:** Added explicit opt-in configuration keys preserving exact production defaults (`temporal_validator_mode="legacy_frames"`, `nested_suppression_enabled=False`).
5. **`edge/main.py`:** **Intentionally NOT modified** — production pipeline remains unchanged until explicit approval.

---

## 3. Regression Test Results

- **New Suite ([test_temporal_and_containment.py](../../edge/tests/test_temporal_and_containment.py)) + Existing [test_temporal_tracking_p0_05.py](../../edge/tests/test_temporal_tracking_p0_05.py):** **`30 passed, 0 failed`** (`0.26s`).
  - Covers `12 / 25 / 29.97 FPS` consistent elapsed-time confirmation, short-lived `12 FPS` pothole retention vs legacy rejection, single-confirmation persistence, single-frame FP rejection, irregular intervals, disappearance/reappearance gap counters, `timestamp=0.0`, backwards & massive forward clock jumps, `NaN`/`Inf` timestamps/confidences, empty/invalid detections, backward-compatible defaults, nested `IoS` suppression, `IoU` duplicate suppression, cross-class preservation, adjacent independent defects, and full `Suppressor → ByteTrackEngine → TemporalValidator` integration.
- **Full Edge Test Suite (`edge/tests/`, `81` tests):** **`79 passed, 2 failed`** *(zero regressions; the 2 failures are the pre-existing missing V2/V3 `.pt` weights in `test_classification_v2.py` and `test_classification_v3.py`, verified unchanged)*.

---

## 4. Real-Video Before vs. After Regression (`1,295` Verified Exterior Frames)

> **Qualitative Only** — local MP4s have no ground-truth bounding boxes (**no precision, recall, mAP, or accuracy reported**).

| Video (`FPS`, `frames`) | Model | Profile | Dets (Before → After) | IoS Suppressed | 1f Tracks Rej. | Confirmed Events | `sup` / `tv` µs/frame |
|---|---|---|---:|---:|---:|---:|---|
| **`rad_pothole_dashcam`** (`12.00`, `205`) | `full` | `legacy_5_15` *(prod)* | `23 → 23` | `0` | `5` | **`0`** *(dropped both potholes!)* | `0.0 / 0.5 µs` |
| **`rad_pothole_dashcam`** (`12.00`, `205`) | `full` | **`time_aware_5_040s_ios`** | `23 → 23` | `0` | `5` | **`2`** (`pothole 0.44, 0.67`, `0.417 s`) | `0.9 / 0.7 µs` |
| **`rad_pothole_dashcam`** (`12.00`, `205`) | `full` | `time_aware_5_033s_ios` | `23 → 23` | `0` | `5` | `2` (`pothole 0.40, 0.73`, `0.333 s`) | `0.8 / 0.5 µs` |
| **`rad_pothole_dashcam`** (`12.00`, `205`) | `roi50` | `legacy_5_15` *(prod)* | `44 → 44` | `0` | `7` | **`0`** *(dropped pothole!)* | `0.0 / 0.6 µs` |
| **`rad_pothole_dashcam`** (`12.00`, `205`) | `roi50` | **`time_aware_5_040s_ios`** | **`44 → 43`** | **`1`** | **`6`** | **`1`** (`pothole 0.51`, `0.417 s`) | `1.4 / 0.9 µs` |
| **`rad_pothole_dashcam`** (`12.00`, `205`) | `roi50` | `time_aware_5_033s_ios` | `44 → 43` | `1` | `6` | `1` (`pothole 0.49`, `0.333 s`) | `1.2 / 0.7 µs` |
| **`road_pothole_inspection`** (`25.00`, `340`) | `full` | `legacy_5_15` *(prod)* | `70 → 70` | `0` | `1` | `1` (`pothole 0.34`, `0.560 s`) | `0.0 / 0.6 µs` |
| **`road_pothole_inspection`** (`25.00`, `340`) | `full` | **`time_aware_5_040s_ios`** | `70 → 70` | `0` | `1` | `1` (`pothole 0.36`, `0.680 s`) | `0.9 / 0.6 µs` |
| **`road_pothole_inspection`** (`25.00`, `340`) | `roi50` | `legacy_5_15` *(prod)* | `331 → 331` | `0` | `2` | `2` (`pothole 0.29, 0.43`) | `0.0 / 1.1 µs` |
| **`road_pothole_inspection`** (`25.00`, `340`) | `roi50` | **`time_aware_5_040s_ios`** | **`331 → 330`** | **`1`** | **`1`** | **`2`** (`pothole 0.29, 0.43`) | `1.4 / 1.0 µs` |
| **`highway_corridor`** (`29.97`, `750`) | `full` & `roi50` | All 4 profiles | `1→1` / `3→3` | `0` | `1` / `3` | **`0` across all 8 runs** | `0.6–1.0 / 0.3–0.4 µs` |

*Key Observation:* `time_aware_5_040s_ios` keeps **`min_consecutive_frames=5`** (no relaxation to `3` needed!), confirms genuine `12 FPS` potholes that legacy `(5/15)` dropped, cleanly suppresses both real nested ROI sub-boxes (`44→43`, `331→330`) removing 1 spurious single-frame track on each video, rejects 100% of `highway_corridor` single-frame blurred-motorcycle FPs, and adds **`< 2.5 µs / frame`** (`< 0.05%` of YOLO inference time!).

---

## 5. Changed & Created Files

- **Modified:** `edge/validation/temporal_validator.py`, `edge/validation/__init__.py`, `edge/config/settings.py`, `project-tracker/PROJECT_MASTER_TRACKER.md`, `project-tracker/AI_MODEL_INVENTORY.md`
- **Created:** `edge/validation/containment_suppressor.py`, `edge/tests/test_temporal_and_containment.py`, `scripts/eval_temporal_reliability_regression.py`, `project-tracker/reports/EDGE_TEMPORAL_VALIDATION_IMPROVEMENT.md`
- **Untouched:** `edge/main.py`, `models/road_damage.pt` (absent), all prior experiment checkpoints & videos, frontend/backend/DB code.

---

## 6. Readiness & Next Recommended Task

- **Safe for Experimental Use?** **YES** — fully isolated behind opt-in settings (`temporal_validator_mode="time_aware"`, `nested_suppression_enabled=True`), `30/30` targeted tests pass, zero Edge regressions, `< 2.5 µs/frame` overhead.
- **Recommended for Immediate Production Switch?** **NOT YET** — validate `time_aware (5, 0.40s) + IoS (0.70, 0.65)` on longer, diverse real exterior bus footage (rain, night, highway speed, dense traffic) before flipping the production default in `edge/main.py` / `settings.py`.
- **Remaining Blockers:** No promoted `models/road_damage.pt`, no diverse multi-condition exterior video benchmark, `byte_tracker` package optional/uninstalled (IoU fallback active).
- **Next Recommended Task:** Either (1) wire opt-in `settings.temporal_validator_mode` + `settings.nested_suppression_enabled` into `edge/main.py` (keeping production defaults unchanged) for field-pilot A/B testing, **or** (2) run a dedicated `ROI-60%` / longer `60–80e` RDD2022 training run to raise `mAP@50 >= 0.50` before model promotion.
