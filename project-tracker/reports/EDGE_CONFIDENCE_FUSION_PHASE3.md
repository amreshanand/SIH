# Edge AI Phase 3 — Confidence Fusion Audit & Experimental Time-Aware Integration Report

> **Final Decision:** **Experimental integration successful; further calibration data required.**
> **Generated:** `2026-12-24`
> **Production Defaults Changed:** **NO** (`temporal_validator_mode="legacy_frames"`, `confidence_fusion_mode="legacy_frames"`, `nested_suppression_enabled=False`, thresholds `60.0 / 80.0` unchanged)
> **Model Weights Changed / Promoted:** **NO** (`models/road_damage.pt` remains absent)
> **Edge Test Suite:** **`100 passed, 2 failed`** *(zero new regressions; 2 failures proven missing V2/V3 `.pt` files)*
> **Primary Evidence:** `edge/tests/test_confidence_fusion_phase3.py` (`12/12` pass), `models/runs/rdd2022_phase3_fusion/phase3_fusion_summary.json`

---

## 1. Phase 1 — Source Audit & Downstream Contracts

- **Exact Formula (`edge/validation/confidence_fusion.py` — uncalibrated heuristic linear sum):**
  `S = 100 × (0.40·c_yolo + 0.20·c_track + 0.15·c_temporal + 0.10·c_road + 0.05·c_gps + 0.10·c_history)`
  - `c_yolo = clamp(yolo_confidence, 0.0, 1.0)`
  - `c_track = clamp(track_age_frames / 30.0, 0.0, 1.0)` *(legacy: `1.00s @ 30 FPS`, `1.20s @ 25 FPS`, **`2.50s @ 12 FPS`**)*
  - `c_temporal = clamp(consecutive_frames / 10.0, 0.0, 1.0)` *(legacy: `0.33s @ 30 FPS`, `0.40s @ 25 FPS`, **`0.83s @ 12 FPS`**)*
  - `c_road = clamp(road_mask_overlap, 0.0, 1.0)`
  - `c_gps`: `1.0` base; `×0.70` if `speed < 3.0 km/h`, `×0.60` if `speed > 90.0 km/h`; `×0.65` if `accuracy > 15.0 m`, `×0.85` if `accuracy > 8.0 m`.
  - `c_history = 1 - exp(-0.5 × historical_observations)` if `> 0` else `0.0` (`hist=1 → 0.3935`).
- **Thresholds (preserved unchanged):** `REJECT < 60.0`, `60.0 ≤ HUMAN_REVIEW < 80.0`, `CONFIRMED_ISSUE ≥ 80.0`. **Scores are heuristic weighted sums, NOT statistically calibrated probabilities.**
- **Downstream Consumers Verified:**
  - `backend/app/schemas/event.py:65`: `fused_score: Optional[float] = Field(default=None, ge=0.0, le=100.0)` *(requires `[0, 100]`)*.
  - `backend/app/services/issue_service.py:139,203,211,311` & `consensus_engine.py:48`: consume `[0, 100]` range unchanged.
  - `frontend/types/index.ts:133`: `fused_score?: number | null`.
- **Bugs Found in Audit:**
  1. Legacy `track_age_frames / 30.0` and `consecutive_frames / 10.0` severely penalized `12 FPS` cameras (`58.77 < 60.0` vs `70.73` at `30 FPS` for the identical `0.50 s` pothole!).
  2. `max(0.0, min(1.0, float('nan')))` in Python silently returned **`1.0` (100% confidence!)** on `NaN` inputs.
  3. `edge/main.py` did not pass `track_age_seconds` or `consecutive_duration_seconds` into `FusionFactors`.

---

## 2. Before / After Implementation (Opt-In & Backward-Compatible)

- **`edge/validation/temporal_validator.py`:** Added `consecutive_first_seen` and property `consecutive_duration_seconds` (resets across gaps and clock jumps, so elapsed duration of the current uninterrupted streak is measured accurately).
- **`edge/validation/confidence_fusion.py`:**
  - Preserves exact legacy defaults (`mode="legacy_frames"`, weights unchanged, thresholds `60.0 / 80.0` unchanged, `[0, 100]` range unchanged).
  - Added opt-in **`mode="time_aware"`** with saturation constants matching `30 FPS` legacy semantics (`track_age_saturation_seconds=1.0`, `consecutive_saturation_seconds=1.0/3.0`).
  - Uses `track_age_seconds` and `consecutive_duration_seconds` when valid/finite/non-negative; falls back cleanly to frame-based terms when absent (`used_track_fallback`, `used_temporal_fallback`).
  - Added `_safe_clamp()` so `NaN`/`Inf` safely map to `0.0` (never `1.0`).
  - Added `calculate_breakdown()` returning raw factors, weighted points, total score, mode, and fallback flags.
  - Added strict constructor validation (`ValueError`).
- **`edge/config/settings.py`:** Added validated opt-in keys (all defaulting to exact legacy production values):
  - `confidence_fusion_mode: str = "legacy_frames"`
  - `confidence_fusion_track_age_saturation_seconds: float = 1.0`
  - `confidence_fusion_consecutive_saturation_seconds: float = 1.0 / 3.0`
  - `confidence_fusion_reject_threshold: float = 60.0`
  - `confidence_fusion_review_threshold: float = 80.0`
- **`edge/main.py`:** Wired settings into `ConfidenceFusionEngine(...)`, passed `track_age_seconds` & `consecutive_duration_seconds` into `FusionFactors`, and added additive `event.metadata["fusion_mode"]`.

---

## 3. Full Edge Test Suite Results

- **Command:** `.venv/bin/pytest edge/tests/ -q --tb=short`
- **Result:** **`100 passed, 2 failed`** (`5.81s`) — **ZERO new regressions**.
  - New `edge/tests/test_confidence_fusion_phase3.py`: **`12 / 12` PASS** (legacy parity, `12/25/30 FPS` invariance at `70.73`, short vs long, gap/clock-jump resets, fallback, `NaN`/`Inf` safety, boundary checks `59.99/60.00/79.99/80.00`, invalid config, **4-way `EdgePipeline` matrix at `12 FPS`**).
  - Pre-existing 2 failures: `test_classification_v2.py:30` & `test_classification_v3.py:28` (proven absent `.pt` files in `models/classification/artifacts/v2/` and `models/classification/v3/artifacts/`).

---

## 4. Controlled 4-Way Real-Video Comparison (`1,295` Exterior Frames — Qualitative Only)

> **Thresholds strictly unchanged (`60.0 / 80.0`). Zero ground-truth event labels on MP4s — no precision/recall/mAP claimed.**

| Video (`FPS`, `f`) | Model | Combo (`TV` × `Fusion`) | TV Conf. | Accepted (`≥60`) | Rejected | Scores | Overhead µs/f |
|---|---|---|---:|---:|---:|---|---:|
| **`rad_pothole_dashcam`** (`12.0`, `205`) | `full` | `1` Legacy × Legacy | `0` | `0` | `0` | `[]` | `3.0` |
| **`rad_pothole_dashcam`** (`12.0`, `205`) | `full` | `2` Time × Legacy | `2` | `0` | `2` | `[49.53, 58.77]` | `3.1` |
| **`rad_pothole_dashcam`** (`12.0`, `205`) | `full` | `3` Legacy × Time | `0` | `0` | `0` | `[]` | `2.2` |
| **`rad_pothole_dashcam`** (`12.0`, `205`) | `full` | **`4` Time × Time** | **`2`** | **`1`** | `1` | **`[59.87, 69.10]`** | `2.3` |
| **`rad_pothole_dashcam`** (`12.0`, `205`) | `roi50` | `1` Legacy × Legacy | `0` | `0` | `0` | `[]` | `2.9` |
| **`rad_pothole_dashcam`** (`12.0`, `205`) | `roi50` | `2` Time × Legacy | `1` | `0` | `1` | `[52.34]` | `2.4` |
| **`rad_pothole_dashcam`** (`12.0`, `205`) | `roi50` | `3` Legacy × Time | `0` | `0` | `0` | `[]` | `2.0` |
| **`rad_pothole_dashcam`** (`12.0`, `205`) | `roi50` | **`4` Time × Time** | **`1`** | **`1`** | `0` | **`[62.67]`** | `2.2` |
| **`road_pothole_inspection`** (`25.0`, `340`) | `full` | All `1–4` | `1` | `0` | `1` | `[52.80–58.93]` | `1.7–2.1` |
| **`road_pothole_inspection`** (`25.0`, `340`) | `roi50` | `1` / `2` / `3` / `4` | `2` | `0 / 0 / 1 / 0` | `2 / 2 / 1 / 2` | `3:[56.81, 62.28]`, `4:[54.44, 54.48]` | `2.8–3.3` |
| **`highway_corridor`** (`29.97`, `750`) | Both | All `1–4` (`8` runs) | **`0`** | **`0`** | **`0`** | `[]` | `1.1–1.4` |

### Component Point Breakdown (`rad_pothole_dashcam` `12 FPS`, `6` frames = `0.417 s` elapsed)
| Model & Track (`avg_conf`) | Mode | `yolo` (40) | `track` (20) | `temp` (15) | `road` (10) | `gps` (5) | `hist` (10) | Total | Action |
|---|---|---:|---:|---:|---:|---:|---:|---:|---|
| `full` T4 (`0.6709`) | Legacy | `26.83` | `4.00` | `9.00` | `10.00` | `5.00` | `3.93` | **`58.77`** | `REJECT` |
| **`full` T4 (`0.6709`)** | **Time-Aware** | `26.83` | **`8.33`** | **`15.00`** | `10.00` | `5.00` | `3.93` | **`69.10`** | **`HUMAN_REVIEW`** |
| `roi50` T1 (`0.5102`) | Legacy | `20.41` | `4.00` | `9.00` | `10.00` | `5.00` | `3.93` | **`52.34`** | `REJECT` |
| **`roi50` T1 (`0.5102`)** | **Time-Aware** | `20.41` | **`8.33`** | **`15.00`** | `10.00` | `5.00` | `3.93` | **`62.67`** | **`HUMAN_REVIEW`** |

*Note on `road_pothole_inspection roi50` (`4_time_tv__time_fusion`):* `track_id=3` had `5` consecutive frames immediately after a gap (`consec_s = 0.16s`, `age_s = 0.56s`), so `c_temporal` scored lower than `legacy_tv__time_fusion` (`62.28`), honestly illustrating why `time_aware` distinguishes uninterrupted duration from post-gap frame count.

---

## 5. Separate RDD2022 Held-Out Test Detector-Confidence Audit *(Single-Frame Only — NOT Event-Level GT)*

| Model (`1,157` imgs, `1,009` GT, `IoU=0.50`) | Category | `n` | p25 | Median | p75 | p90 | `% ≥ 0.60` | `% ≥ 0.70` |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| **`full`** | TP | `309` | `0.3383` | **`0.4609`** | `0.6147` | `0.7644` | `28.2%` | `17.8%` |
| **`full`** | FP | `187` | `0.2885` | **`0.3310`** | `0.4268` | `0.5338` | `4.8%` | `1.6%` |
| **`roi50`** | TP | `335` | `0.3629` | **`0.4904`** | `0.6406` | `0.7704` | `31.9%` | `17.6%` |
| **`roi50`** | FP | `222` | `0.2940` | **`0.3682`** | `0.4634` | `0.5876` | `9.0%` | `4.5%` |

**Calibration Readiness Assessment:** `TP` and `FP` confidences separate cleanly (medians `0.46–0.49` vs `0.33–0.37`), **but 68–72% of true single-frame RDD2022 detections fall below `0.60` raw confidence**. Proper statistical calibration of fusion weights and `60 / 80` thresholds requires **labeled video-sequence / event-level ground truth** (multi-condition exterior bus clips with ground-truth track IDs, defect labels, GPS speed/accuracy, and verified human `ACCEPT`/`REJECT` outcomes across rain, night, highway, and urban traffic). **Thresholds and weights were intentionally NOT altered.**

---

## 6. Changed & Created Files

- **Modified:** `edge/validation/temporal_validator.py`, `edge/validation/confidence_fusion.py`, `edge/config/settings.py`, `edge/main.py`, `project-tracker/PROJECT_MASTER_TRACKER.md`, `project-tracker/AI_MODEL_INVENTORY.md`
- **Created:** `edge/tests/test_confidence_fusion_phase3.py`, `scripts/eval_phase3_fusion_ab.py`, `project-tracker/reports/EDGE_CONFIDENCE_FUSION_PHASE3.md`
- **Untouched:** `models/road_damage.pt` (absent), all checkpoints/datasets/videos, backend/frontend/DB code.

---

## 7. Final Decision

**Experimental integration successful; further calibration data required.**

Production defaults remain `legacy_frames` (`60.0 / 80.0`) with zero deployments, zero training, zero model promotion, and zero Git commits/pushes.
