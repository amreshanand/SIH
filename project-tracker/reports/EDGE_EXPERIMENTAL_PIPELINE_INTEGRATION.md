# Edge AI Phase 2 — Experimental Pipeline Integration Report

> **Status:** **INTEGRATED (OPT-IN ONLY) — PRODUCTION DEFAULTS UNCHANGED**
> **Generated:** `2026-12-24`
> **Production Model (`models/road_damage.pt`):** **ABSENT / UNCHANGED / NOT PROMOTED**
> **Edge Test Suite:** **`88 passed, 2 failed`** *(zero new regressions; both failures proven pre-existing missing V2/V3 `.pt` weights)*
> **Primary Evidence:** `edge/tests/test_experimental_pipeline_integration.py` (`9/9` pass), `models/runs/rdd2022_phase2_ab/phase2_ab_summary.json`

---

## 1. Execution Order & Configuration Integration (`edge/main.py` & `edge/config/settings.py`)

Verified actual execution order inside `EdgePipeline._process_frame()`:
1. `source.read()` → optional `FrameStabilizer.stabilize(frame)`.
2. Timestamp selection: `now = wall_now if frame_timestamp is None else float(frame_timestamp)` *(new optional kwarg preserves default `time.time()` while allowing exact media timestamps for video files and deterministic tests)*.
3. `self.inference.infer(frame)` → `(vehicles, defects)`.
4. **NEW (Opt-In, OFF by default):** `if self.containment_suppressor is not None and defects:` → `self.containment_suppressor.suppress_with_stats(defects)` **pre-tracking** *(defects only; prevents nested sub-boxes from spawning competing track IDs; vehicles/pedestrians untouched)*.
5. `self.tracker.process(all_detections, frame)` *(ByteTrack / IoU fallback)*.
6. Road mask (`RoadSegmenter`) → area (`AreaValidator`) → negative exclusion (`NEGATIVE_EXCLUSION_CLASSES`).
7. **CONFIG-WIRED (Defaults = exact legacy):** `self.temporal_validator.update_frame(valid_defects, defect_overlap_map, timestamp=now)`.
8. `ConfidenceFusionEngine.evaluate(factors)` → `event_engine.process_detection(...)` → additive metadata keys (`temporal_mode`, `track_age_seconds`, `disappearance_gaps`) preserving 100% of existing event format & API contracts.

### Configuration Examples (`.env` / Environment Variables)

**Default Production (unchanged legacy behavior):**
```env
TEMPORAL_VALIDATOR_MODE=legacy_frames
TEMPORAL_MIN_CONSECUTIVE_FRAMES=5
TEMPORAL_MIN_TRACK_AGE_FRAMES=15
TEMPORAL_WINDOW_SECONDS=3.0
TEMPORAL_PURGE_TIMEOUT_SECONDS=4.0
NESTED_SUPPRESSION_ENABLED=false
```

**Experimental Opt-In Profile (for controlled field-pilot A/B testing only):**
```env
TEMPORAL_VALIDATOR_MODE=time_aware
TEMPORAL_MIN_CONSECUTIVE_FRAMES=5
TEMPORAL_MIN_TRACK_AGE_SECONDS=0.40
TEMPORAL_MAX_FRAME_GAP_SECONDS=0.35
TEMPORAL_WINDOW_SECONDS=3.0
NESTED_SUPPRESSION_ENABLED=true
NESTED_SUPPRESSION_IOS_THRESHOLD=0.70
NESTED_SUPPRESSION_IOU_DUP_THRESHOLD=0.65
```

Centralized `@model_validator(mode="after")` in `edge/config/settings.py` rejects invalid modes, `min_track_age_seconds > window_seconds`, non-positive gaps/windows/consecutive counts, and out-of-range IoS/IoU thresholds at startup.

---

## 2. Full Edge Test Suite & Direct V2/V3 Failure Evidence

- **Command:** `.venv/bin/pytest edge/tests/ -q --tb=short`
- **Result:** **`88 passed, 2 failed`** (`4.06s`) — **ZERO new regressions**
  - New `edge/tests/test_experimental_pipeline_integration.py`: **`9 / 9` PASS** (legacy default, `time_aware`, IoS-only, both+JSON serialization, empty frames, multi-defect/cross-class overlap, tracking gap + clock jump, downstream fusion interaction, invalid `Settings` combinations).
  - Prior `edge/tests/test_temporal_and_containment.py`: **`18 / 18` PASS**.
  - Prior `edge/tests/test_temporal_tracking_p0_05.py`: **`12 / 12` PASS**.
- **Direct Evidence for the 2 Failures (Pre-Existing Missing Weights):**
  - `test_classification_v2.py:30` (`assert adapter.is_available`) & `test_classification_v3.py:28` (`assert v2.is_available`):
  - Verified directly on disk: `models/classification/artifacts/v2/` contains **no `.pt` file** (only `MODEL_V2_EVALUATION.json`, `class_mapping_v2.json`, `model_config_v2.json`); `models/classification/v3/artifacts/` contains **no `.pt` file** (only `class_mapping_v3.json`, `model_config_v3.json`). Completely unrelated to this phase.

---

## 3. Real-Video 4-Way A/B Test (`1,295` Verified Exterior Frames — Qualitative Only)

> **No ground-truth bounding boxes exist on these local MP4s — zero precision, recall, mAP, or accuracy claimed.**

| Video (`FPS`, `f`) | Model | Config | Dets (`B→A`) | IoS | Tracks (`1f`) | TV Confirmed | `Fusion≥60` | Top Fused Score | Post-Inf µs/f |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|
| **`rad_pothole_dashcam`** (`12.0`, `205`) | `full` | `A_legacy_baseline` | `23→23` | `0` | `8` (`5`) | **`0`** | `0` | — | `3.9` |
| **`rad_pothole_dashcam`** (`12.0`, `205`) | `full` | `B_time_aware_only` | `23→23` | `0` | `8` (`5`) | **`2`** (`0.44, 0.67`) | `0` | `58.77` | `3.1` |
| **`rad_pothole_dashcam`** (`12.0`, `205`) | `full` | `C_ios_only` | `23→23` | `0` | `8` (`5`) | **`0`** | `0` | — | `2.8` |
| **`rad_pothole_dashcam`** (`12.0`, `205`) | `full` | **`D_both_experimental`** | `23→23` | `0` | `8` (`5`) | **`2`** (`0.44, 0.67`) | `0` | `58.77` | `2.9` |
| **`rad_pothole_dashcam`** (`12.0`, `205`) | `roi50` | `A_legacy_baseline` | `44→44` | `0` | `17` (`7`) | **`0`** | `0` | — | `2.8` |
| **`rad_pothole_dashcam`** (`12.0`, `205`) | `roi50` | `B_time_aware_only` | `44→44` | `0` | `17` (`7`) | **`1`** (`0.51`) | `0` | `52.34` | `2.2` |
| **`rad_pothole_dashcam`** (`12.0`, `205`) | `roi50` | `C_ios_only` | `44→43` | **`1`** | **`16` (`6`)** | **`0`** | `0` | — | `2.5` |
| **`rad_pothole_dashcam`** (`12.0`, `205`) | `roi50` | **`D_both_experimental`** | **`44→43`** | **`1`** | **`16` (`6`)** | **`1`** (`0.51`) | `0` | `52.34` | `2.4` |
| **`road_pothole_inspection`** (`25.0`, `340`) | `full` | `A / C` (legacy) | `70→70` | `0` | `6` (`1`) | `1` (`0.345`) | `0` | `57.73` | `2.1–2.2` |
| **`road_pothole_inspection`** (`25.0`, `340`) | `full` | `B / D` (time-aware) | `70→70` | `0` | `6` (`1`) | `1` (`0.359`) | `0` | `52.80` | `1.7–2.0` |
| **`road_pothole_inspection`** (`25.0`, `340`) | `roi50` | `A / B` (no IoS) | `331→331` | `0` | `4` (`2`) | `2` (`0.29, 0.43`) | `0` | `58.08` | `4.0–4.1` |
| **`road_pothole_inspection`** (`25.0`, `340`) | `roi50` | **`C / D` (IoS ON)** | **`331→330`** | **`1`** | **`3` (`1`)** | `2` (`0.29, 0.43`) | `0` | `58.08` / `53.58` | `4.5–4.7` |
| **`highway_corridor`** (`29.97`, `750`) | Both | All `A/B/C/D` | `1→1` / `3→3` | `0` | `1` / `3` | **`0` all 8** | **`0` all 8** | — | `1.1–1.4` |

### Critical Downstream Discovery: `ConfidenceFusionEngine` Blocker
**ALL `24 / 24` real-video runs yielded `fusion_ok = 0`** (`reject_threshold=60.0`), **even when `TemporalValidator` confirmed genuine potholes!**
- Why? `edge/validation/confidence_fusion.py:74–77` uses **frame-based** `track_age_frames / 30.0` (20% weight) and `consecutive_frames / 10.0` (15% weight).
- On real `12 FPS` footage (`rad_pothole_dashcam`, `full`, `avg_conf=0.6709`, `6` frames), `fused_score = 58.77 < 60.0` → **`REJECT`!**
- Even under `legacy_5_15` (`road_pothole_inspection`, `roi50`, `avg_conf=0.4285`, `15` frames), `fused_score = 58.08 < 60.0` → **`REJECT`!**
- `ConfidenceFusionEngine` was **NOT** silently modified (per strict safety rules). Fixing this requires an explicit, separately approved phase to make `ConfidenceFusionEngine` **time-aware + calibrated against real RDD2022 confidences**!

---

## 4. Changed & Created Files

- **Modified:** `edge/config/settings.py`, `edge/main.py`, `project-tracker/PROJECT_MASTER_TRACKER.md`, `project-tracker/AI_MODEL_INVENTORY.md`
- **Created:** `edge/tests/test_experimental_pipeline_integration.py`, `scripts/eval_phase2_pipeline_ab.py`, `project-tracker/reports/EDGE_EXPERIMENTAL_PIPELINE_INTEGRATION.md`
- **Untouched:** `edge/validation/confidence_fusion.py`, `models/road_damage.pt` (absent), all prior checkpoints/videos, backend/frontend/DB code.

---

## 5. Remaining Blockers & Next Recommended Task

1. **`ConfidenceFusionEngine` Frame-Based Scoring & Threshold Calibration (NEW #1 BLOCKER):** Make `track_stability` / `temporal_persistence` elapsed-time aware and evaluate `reject_threshold` (`60.0`) against verified real detections so genuine confirmed potholes are not silently rejected (`58.77 < 60.0`).
2. **Model Quality (`models/road_damage.pt` unpromoted):** Train dedicated `ROI-60%` or longer `60–80e` RDD2022 model (optionally multi-country) to raise test `mAP@50 ≥ 0.50`.
3. **Diverse Exterior Footage:** Capture longer multi-condition exterior bus MP4s (night/rain/highway/dense traffic) before enabling experimental flags as production defaults.
