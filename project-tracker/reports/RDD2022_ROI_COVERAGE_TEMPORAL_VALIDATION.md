# RDD2022 ROI Coverage (`Full` / `ROI-50%` / `ROI-60%`) & Temporal Validation Report

> **Evaluation Type:** **QUALITATIVE ONLY** *(zero ground-truth bounding boxes on local MP4 videos — **no precision, recall, mAP, or accuracy reported or invented**)*
> **Generated:** `2026-12-24`
> **Production Weights (`models/road_damage.pt`):** **ABSENT / UNCHANGED / NOT PROMOTED**
> **Production Config (`edge/main.py`, `TemporalValidator`):** **UNCHANGED**
> **Primary Evidence:** `models/runs/rdd2022_roi_coverage_eval/roi_coverage_temporal_summary.json`, `roi_coverage_temporal_detections.csv`, `2×2` comparison videos & sample frames under `models/runs/rdd2022_roi_coverage_eval/`

---

## 1. Phase 1 — Formal Footage Classification Correction (Prior Outputs Preserved)

The earlier report [RDD2022_REAL_VIDEO_EVALUATION.md](./RDD2022_REAL_VIDEO_EVALUATION.md) and its raw outputs under `models/runs/rdd2022_video_eval/` remain **preserved untouched**. This document records the formal exterior-footage classification used for all statistics below:

| Video | Classification | Verification Basis | Included in Exterior Stats? |
|---|---|---|---|
| **`rad_pothole_dashcam.mp4`** (`1920×1080 @ 12.00 FPS`, `205` f) | **EXTERIOR** | Windshield-mounted Bengaluru urban street dashcam | **YES (`205` frames)** |
| **`road_pothole_inspection.mp4`** (`640×360 @ 25.00 FPS`, `340` f) | **EXTERIOR** | Close-up stock pothole footage (`iStock` watermark; 2 potholes) | **YES (`340` frames)** |
| **`highway_corridor.mp4`** (`640×360 @ 29.97 FPS`, `750` f) | **EXTERIOR** | Forward-facing Indian street/market corridor (bikes, shadows, blur) | **YES (`750` frames)** |
| *`bad_road_15min.mp4`* (`640×360 @ 29.97 FPS`, `40,519` f) | **CABIN / DRIVER VIEW** | **12/12 evenly spaced frames across full 22.5 min** (`bad_road_15min_grid.jpg`, incl. `f=1800–2099`) show bus steering wheel, dashboard, passengers | **NO (excluded)** |
| *`bus_preview.mp4`* (`640×360 @ 29.97 FPS`, `1,800` f) | **CABIN / DRIVER VIEW** | Frame 300 visually verified (steering wheel fills bottom 50%) | **NO (excluded)** |
| *`bus_cabin_view.mp4`* (`960×720 @ 30.00 FPS`, `5,400` f) | **CABIN** | Interior passenger cabin | **NO (excluded)** |

**Total Eligible Exterior Frames:** **`1,295` frames** (`3` videos). *(Limitation: no genuinely diverse multi-angle exterior night/rain/highway-speed dashcam MP4s exist in the repository; no external videos were downloaded.)*

---

## 2. Checkpoints & Critical ROI-60% Disclosure

| Checkpoint | Verified SHA-256 (matched `RDD2022_30E_COMPARATIVE_EVALUATION.md`) |
|---|---|
| **`full_pt`** (`rdd2022_full_3cls_640_30e/weights/best.pt`) | `e87a50fb853b8ebe8443fcd59480cfa22601db562539255ee4b1bd25277e602e` |
| **`roi50_pt`** (`rdd2022_roi50_3cls_640_30e/weights/best.pt`) | `8f9792eb9872d9c20d1f36be830aa2c39b795a7f6e71b89ccde61b0f68e4c464` |

> **Critical Methodological Disclosure (`ROI-60%`):** No ROI-60%-trained checkpoint exists (additional training is prohibited in this task). Therefore **two** zero-retraining inference-crop configurations were tested:
> - **`roi60_roiwt`:** `roi50_pt` applied to bottom 60% (`y >= 0.40 * h`, mapped back `+y0`).
> - **`roi60_fullwt`:** `full_pt` applied to bottom 60% (`y >= 0.40 * h`, mapped back `+y0`) — control isolating crop geometry vs. weight training bias.

**Identical Protocol Across All 4 Configs:** `conf = 0.25`, `nms_iou = 0.50`, `imgsz = 640`, `device = mps` (Apple M4), `stride = 1`.
**Real Edge Tracking & Temporal Validation (Unmodified Production Code):**
- `ByteTrackEngine()` (IoU fallback active because `byte_tracker` pkg is uninstalled; `iou_threshold=0.3`, `max_lost_frames=10`).
- **Production `TemporalValidator(min_consecutive_frames=5, min_track_age_frames=15, window_seconds=3.0)`** (exact args from `edge/main.py:149–153`).
- **Diagnostic-only sensitivity pass:** `TemporalValidator(min_consecutive_frames=3, min_track_age_frames=5, window_seconds=3.0)` — **never** changes production code.

---

## 3. Controlled Comparison Results (`1,295` Exterior Frames)

### A. `rad_pothole_dashcam.mp4` (`1920×1080 @ 12.00 FPS`, `205` frames)
| Config | Dets (`D00/D20/D40`) | Hit Frames (%) | Consec. Persist (`IoU≥0.30`) | Intra-Dup `IoU≥0.50` / Nested `IoS≥0.70` | Tracks (`1f` / `gaps`) | Max Streak | Prod TV `(5/15)` Confirmed | Diag TV `(3/5)` Confirmed | Speed (`crop/pre/inf/post` ms) | Wall FPS |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|
| **`full`** | `23` (`2/3/18`) | `23` (`11.2%`) | **`65.2%`** | `0` / **`0`** | `8` (`5` / `0`) | **`9`** | `0` | `2` (`pothole 0.40, 0.73`) | `—/1.62/2.63/2.79` (`7.25`) | `137.85` |
| **`roi50`** | `44` (`21/7/16`) | `38` (`18.5%`) | `40.9%` | `0` / `1` | `17` (`7` / `6`) | `8` | `0` | `5` (`pothole 0.49`, `D20`, `3×D00`) | `0.001/0.64/2.53/1.57` (`4.98`) | `200.66` |
| **`roi60_roiwt`** | `40` (`12/10/18`) | `37` (`18.1%`) | `42.5%` | `0` / `2` | `16` (`9` / `4`) | `8` | `0` | `3` (`pothole 0.52`, `D20`, `D00`) | `0.001/0.73/2.49/1.99` (`5.46`) | `183.13` |
| **`roi60_fullwt`** | `28` (`5/11/12`) | `27` (`13.2%`) | `42.9%` | `0` / `1` | `8` (`4` / `2`) | `6` | `1` (`D20 0.28`) | `4` (`2×pothole`, `D20`, `D00`) | `0.001/0.56/1.92/1.90` (`4.54`) | **`220.08`** |

### B. `road_pothole_inspection.mp4` (`640×360 @ 25.00 FPS`, `340` frames)
| Config | Dets (`D00/D20/D40`) | Hit Frames (%) | Consec. Persist (`IoU≥0.30`) | Intra-Dup `IoU≥0.50` / Nested `IoS≥0.70` | Tracks (`1f` / `gaps`) | Max Streak | Prod TV `(5/15)` Confirmed | Diag TV `(3/5)` Confirmed | Speed (`crop/pre/inf/post` ms) | Wall FPS |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|
| **`full`** | `70` (`0/0/70`) | `70` (`20.6%`) | `75.7%` | `0` / `0` | `6` (`1` / `3`) | `23` | `1` (`pothole 0.34`, upper) | `3` (`upper` re-acquired) | `—/0.41/2.21/2.12` (`4.97`) | `201.26` |
| **`roi50`** | **`331`** (`0/0/331`) | **`330` (`97.1%`)** | **`97.9%`** | `0` / `1` | `4` (`2` / `1`) | **`142`** | **`2`** (`pothole 0.29, 0.43`, foreground) | `2` (`foreground`) | `0.001/0.28/2.07/2.99` (`6.03`) | `165.88` |
| **`roi60_roiwt`** | `26` (`0/0/26`) | `25` (`7.4%`) | `57.7%` | `0` / `1` | `4` (`3` / `1`) | `7` | `1` (`pothole 0.33`) | `1` (`pothole 0.33`) | `0.001/0.33/2.04/1.35` (`3.84`) | **`260.26`** |
| **`roi60_fullwt`** | **`0`** (`0/0/0`) | `0` (`0.0%`) | `0.0%` | `0` / `0` | `0` (`0` / `0`) | `0` | **`0`** | **`0`** | `0.001/0.28/2.03/1.57` (`3.96`) | `252.31` |

### C. `highway_corridor.mp4` (`640×360 @ 29.97 FPS`, `750` frames — blur/bikes/shadow FP stress test)
| Config | Dets (`D00/D20/D40`) | Hit Frames (%) | Consec. Persist | Intra-Dup / Nested | Tracks (`1f` / `gaps`) | Prod TV `(5/15)` Confirmed | Diag TV `(3/5)` Confirmed | Speed (`crop/pre/inf/post` ms) | Wall FPS |
|---|---:|---:|---:|---:|---:|---:|---:|---|---:|
| **`full`** | `1` (`0/0/1`) | `1` (`0.1%`) | `0.0%` | `0` / `0` | `1` (`1` / `0`) | **`0`** | **`0`** | `—/0.38/2.20/1.91` (`4.59`) | `218.05` |
| **`roi50`** | `3` (`1/0/2`) | `3` (`0.4%`) | `0.0%` | `0` / `0` | `3` (`3` / `0`) | **`0`** | **`0`** | `0.001/0.34/2.11/1.30` (`3.84`) | `260.55` |
| **`roi60_roiwt`** | `2` (`1/0/1`) | `2` (`0.3%`) | `0.0%` | `0` / `0` | `2` (`2` / `0`) | **`0`** | **`0`** | `0.001/0.30/1.94/1.33` (`3.65`) | **`274.12`** |
| **`roi60_fullwt`** | `0` (`0/0/0`) | `0` (`0.0%`) | `0.0%` | `0` / `0` | `0` (`0` / `0`) | **`0`** | **`0`** | `0.001/0.33/2.04/1.48` (`3.93`) | `254.16` |

---

## 4. Key Findings & Visually Verified Observations

1. **Critical Production `TemporalValidator(5, 15, 3.0s)` Finding (12 FPS Urban Dashcam):**
   - **Production `TemporalValidator(min_consecutive_frames=5, min_track_age_frames=15)` DROPPED the genuine Bengaluru pothole (`rad_pothole_dashcam f=5–9`, `avg_conf=0.40–0.52` AND `f=44–48`, `avg_conf=0.73`!) on ALL THREE primary configs (`full=0`, `roi50=0`, `roi60_roiwt=0`)!**
   - **Root Cause:** At `12 FPS`, `min_track_age_frames=15` demands **`1.25 s` of continuous visibility**, which exceeds the ~`0.5–0.8 s` window a foreground pothole remains in view under a moving urban vehicle!
   - **Diagnostic `(3, 5, 3.0s)` (`0.42 s @ 12 FPS`)** retained those genuine potholes (**`2` Full, `5` ROI-50%, `3` ROI-60%**) while **still confirming `0` false positives across all `750` frames of `highway_corridor.mp4`**!
   - *Important Honesty Note:* We do **not** claim `3/5` suppresses all possible false positives on longer/noisier footage (only verified on these 3 clips, and `roi50`'s `3/5` confirmed `3` longitudinal-crack tracks whose true-vs-FP status lacks GT annotation). Production `edge/main.py` was **NOT** modified.

2. **Zero-Retraining `ROI-60%` Fails Under Crop-Scale Mismatch (`road_pothole_inspection.mp4`):**
   - `ROI-50% (roi50_pt)`: **`331` dets** (`2` prod-confirmed tracks, max streak `142` frames).
   - `ROI-60% (roi50_pt*)`: dropped **`12.7×` to `26` dets** (`cmp2x2_f00135.jpg`: `0` dets on the giant pothole!).
   - `ROI-60% (full_pt*)`: dropped to **`0` dets** across all `340` frames!
   - **Conclusion:** Changing the inference crop without matching training crop distribution breaks scale/aspect calibration on close-up potholes. **ROI-60% CANNOT be judged viable or rejected fairly without training a dedicated ROI-60% checkpoint.**

3. **Duplicate & Nested Boxes (`IoU ≥ 0.50` vs. Containment `IoS ≥ 0.70`):**
   - **Zero** classic duplicate pairs (`IoU >= 0.50`, same class) occurred across all `1,295` frames × `4` configs.
   - **Nested sub-boxes (`IoS >= 0.70`)** occurred **only** on `roi50_pt` (`rad_pothole_dashcam f=6`: `D40 0.52 + 0.26` and `roi60_roiwt`: `0.48 + 0.41`), plus `1` on `roi60_fullwt` and `1` on `roi50` in `inspection` — **`0` nested pairs on `full_pt`!** Standard NMS (`IoU=0.50`) misses nested sub-boxes; adding containment suppression (IoS) would clean them up.

4. **Track Fragmentation & Disappear/Reappear Gaps:**
   - `full_pt` on `rad_pothole_dashcam` had **`0` gaps** (cleanest continuity, `65.2%` persistence, max streak `9`).
   - `roi50_pt` had **`6` tracks with gaps** (flicker on faint cracks), showing that while ROI-50% detects more faint defects, its raw frame-to-frame stability is noisier on wide-angle urban asphalt.

5. **False-Positive Check (Blur / Vehicles / Shadows / Markings):**
   - On `highway_corridor.mp4`, **all 4 configs** emitted `0–3` isolated 1-frame detections (e.g., blurred motorcycle `f=16` Full `D40 0.26`, visually confirmed in `cmp2x2_f00016.jpg`) — **100% of them rejected** by **both** `(5/15)` and `(3/5)` `TemporalValidator`.
   - Shadows and lane markings on `rad_pothole_dashcam` (`f=51, f=153`) produced **`0` confirmed false positives**.

---

## 5. Artifacts Generated (`models/runs/rdd2022_roi_coverage_eval/` — Gitignored)

- Summary & CSV: `roi_coverage_temporal_summary.json`, `roi_coverage_temporal_detections.csv`
- Cabin-exclusion proof: `bad_road_scan/bad_road_15min_grid.jpg`
- `2×2` comparison videos & sample frames: `<video>/<video>_2x2_compare.mp4`, `<video>/sample_frames/cmp2x2_f*.jpg`
- Evaluation script: `scripts/eval_rdd2022_roi_coverage_temporal.py`

---

## 6. Recommendation (STOP — Zero Promotion / Zero Training / Zero Prod Edits)

1. **Do NOT use inference-time ROI-60% cropping with mismatched `full_pt` or `roi50_pt` weights** — proven to cause severe scale/aspect collapse (`331 → 26 → 0` on `road_pothole_inspection.mp4`).
2. **Between the two *matched* checkpoints today:**
   - **`ROI-50%` (`roi50_pt`)** wins on held-out RDD2022 test (`0.3953` vs `0.3830`), foreground pothole tracking (`97.1%` vs `20.6%`), and speed on `1080p` (`200.7` vs `137.8 FPS`), **but** is blind above `y=h/2` and emits nested boxes (`IoS ≥ 0.70`).
   - **`Full-Frame` (`full_pt`)** wins on `D20` (`0.5491`), zero nested boxes, cleaner urban track continuity (`0` gaps), and full vertical coverage (catching upper potholes).
3. **If you want ROI-60% evaluated fairly next:** approve training a **dedicated ROI-60% checkpoint** (and consider **FPS-aware `TemporalValidator`** parameters — e.g. `min_track_age_seconds` instead of hardcoded `15` frames — plus IoS containment suppression as a separate approved Edge change!).

**Stopped cleanly after evaluation. Awaiting explicit user approval before any training, promotion, or Edge config change.**
