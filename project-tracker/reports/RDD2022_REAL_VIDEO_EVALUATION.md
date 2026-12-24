# RDD2022 India 30-Epoch YOLOv8n — Real-World Dashcam Video Validation Report

> **Evaluation Type:** **QUALITATIVE ONLY** *(existing local MP4 footage has **NO** frame-level RDD2022 ground-truth bounding boxes — **zero precision, recall, mAP, or accuracy fabricated**)*
> **Generated:** `2026-12-24`
> **Production Weights (`models/road_damage.pt`):** **ABSENT / UNCHANGED / NOT PROMOTED**
> **Primary Evidence:** `models/runs/rdd2022_video_eval/video_eval_summary.json`, `video_eval_detections.csv` (`473` logged detections), annotated videos & side-by-side sample frames under `models/runs/rdd2022_video_eval/`

---

## 1. Verified Checkpoints & Protocol

| Model | Path | Verified SHA-256 (matched `RDD2022_30E_COMPARATIVE_EVALUATION.md`) |
|---|---|---|
| **Full-Frame (30e)** | `models/runs/rdd2022_full_3cls_640_30e/weights/best.pt` | `e87a50fb853b8ebe8443fcd59480cfa22601db562539255ee4b1bd25277e602e` |
| **ROI-50% (30e)** | `models/runs/rdd2022_roi50_3cls_640_30e/weights/best.pt` | `8f9792eb9872d9c20d1f36be830aa2c39b795a7f6e71b89ccde61b0f68e4c464` |

- **Identical Inference Protocol:** `conf = 0.25`, `nms_iou = 0.50`, `imgsz = 640`, `device = mps` (Apple M4), `stride = 1` (every sampled frame evaluated identically by both models).
- **ROI-50% Mapping:** Bottom half `frame[h//2:, :]` fed to ROI-50%; predicted `y1, y2` shifted back by `+(h // 2)` and clamped to `[0, h]`, keeping output video resolution, FPS, and timestamps identical to source.

---

## 2. Local Videos Evaluated & Excluded

| Video | Resolution | FPS | Total Frames | Frames Evaluated | Duration Evaluated | Scene Content (Visually Verified) |
|---|---|---:|---:|---:|---:|---|
| **`rad_pothole_dashcam.mp4`** | `1920×1080` | `12.00` | `205` | **`205`** (`0–204`, stride `1`) | `17.08 s` | Real Bengaluru urban street dashcam (potholes, cracks, traffic, shadows, shops) |
| **`road_pothole_inspection.mp4`** | `640×360` | `25.00` | `340` | **`340`** (`0–339`, stride `1`) | `13.60 s` | Close-up stock pothole footage (`iStock` watermark; 2 large asphalt potholes) |
| **`highway_corridor.mp4`** | `640×360` | `29.97` | `750` | **`750`** (`0–749`, stride `1`) | `25.03 s` | Motion-blurred Indian market/street corridor with parked/passing bikes & shadows |
| **`bad_road_15min.mp4` (sample)** | `640×360` | `29.97` | `40,519` | **`300`** (`1800–2099`, stride `1`) | `10.01 s` | **DISCLOSURE:** This sampled clip is **inside the bus cabin** (steering wheel/floorboard), NOT exterior road |
| *`bus_preview.mp4`* | `640×360` | `29.97` | `1,800` | *Excluded* | — | Visually checked frame 300: interior driver/dashboard shot (steering wheel fills bottom 50%) |
| *`bus_cabin_view.mp4`* | `960×720` | `30.00` | `5,400` | *Excluded* | — | Interior passenger cabin footage (irrelevant to road defects) |

*Total frames evaluated identically by BOTH models: **`1,595` frames**.*

---

## 3. Detection Counts, Consistency & Inference Speed

| Video | Model | Total Dets | Frames w/ Det (%) | D00 / D20 / D40 | Avg / Max Conf | Consec. Persist (`IoU≥0.30`) | 3+ Frame Streak | Speed (`crop / pre / inf / post` ms) | Wall FPS |
|---|---|---:|---:|---|---:|---:|---:|---|---:|
| **`rad_pothole_dashcam`** (`205` f) | **Full** | `23` | `23` (`11.2%`) | `2 / 3 / 18` | `0.493 / 0.895` | `65.2%` | `52.2%` | `— / 1.14 / 2.44 / 6.74` (`10.50` ms) | `95.24` |
| **`rad_pothole_dashcam`** (`205` f) | **ROI-50%** | `44` | `38` (`18.5%`) | `21 / 7 / 16` | `0.419 / 0.721` | `40.9%` | `20.5%` | `0.002 / 0.59 / 2.54 / 3.41` (`6.66` ms) | **`150.20`** |
| **`road_pothole_inspection`** (`340` f) | **Full** | `70` | `70` (`20.6%`) | `0 / 0 / 70` | `0.322 / 0.426` | `75.7%` | `61.4%` | `— / 0.56 / 2.17 / 3.62` (`6.44` ms) | `155.18` |
| **`road_pothole_inspection`** (`340` f) | **ROI-50%** | **`331`** | **`330` (`97.1%`)** | `0 / 0 / 331` | `0.295 / 0.605` | **`97.9%`** | **`96.4%`** | `0.001 / 0.27 / 2.10 / 2.34` (`4.79` ms) | **`208.88`** |
| **`highway_corridor`** (`750` f) | **Full** | `1` | `1` (`0.1%`) | `0 / 0 / 1` | `0.259 / 0.259` | **`0.0%`** | **`0.0%`** | `— / 0.67 / 2.23 / 3.43` (`6.44` ms) | `155.37` |
| **`highway_corridor`** (`750` f) | **ROI-50%** | `3` | `3` (`0.4%`) | `1 / 0 / 2` | `0.322 / 0.357` | **`0.0%`** | **`0.0%`** | `0.002 / 0.29 / 2.17 / 1.72` (`4.27` ms) | **`234.27`** |
| **`bad_road_15min` cabin** (`300` f) | **Full** | **`0`** | `0` (`0.0%`) | `0 / 0 / 0` | `—` | `—` | `—` | `— / 0.64 / 2.14 / 3.38` (`6.24` ms) | `160.24` |
| **`bad_road_15min` cabin** (`300` f) | **ROI-50%** | `1` | `1` (`0.3%`) | `1 / 0 / 0` | `0.372 / 0.372` | `0.0%` | `0.0%` | `0.001 / 0.27 / 2.09 / 1.66` (`4.10` ms) | **`243.82`** |

*Intra-frame duplicate pairs (`IoU >= 0.50`, same class): **`0`** across all 4 videos for both models (though visual inspection caught one nested sub-box with `IoU < 0.50` below).*

---

## 4. Visual Verification — True Detections, False Positives & Misses

All sample frames below were visually inspected directly at `models/runs/rdd2022_video_eval/<video>/sample_frames/`:

1. **Major Real-World Improvement Over RAD `exp02` (`rad_pothole_dashcam.mp4`, `f=6`, `t=0.50s`):**
   - Previously, `exp02_rad_roaddamages_1cls` had **`0` detections at `conf >= 0.50`** on this exact MP4.
   - Now, **BOTH** Full-Frame and ROI-50% lock onto the real foreground pothole dead-center at **`D40 0.52`**!
   - *Nested Duplicate Note:* ROI-50% emitted a second overlapping box (`D40 0.26`) inside the same pothole (`IoU < 0.50`, so standard NMS kept both).
2. **ROI-50% Sensitivity on Faint Surface Cracks (`rad_pothole_dashcam.mp4`, `f=19`, `t=1.58s`):**
   - ROI-50% detected faint foreground longitudinal/alligator cracking (`D00 0.27`, `D20 0.32`) that Full-Frame missed (`0` dets).
3. **Classic Missed Visible Road Damage (`rad_pothole_dashcam.mp4`, `f=102`, `t=8.50s`):**
   - Broken concrete/gravel shoulder trench clearly visible in lower center-left foreground — **BOTH models missed it (`0` dets)**.
4. **Robustness Under Shadows, Markings & Traffic (`rad_pothole_dashcam.mp4`, `f=51` & `f=153`):**
   - Bright sun/hard overpass shadows (`f=51`) and dense Indian traffic with scooters, cars, SUV, and pedestrians (`f=153`) produced **`0` false alarms** for both models.
5. **ROI Blind Spot vs. Foreground Persistence (`road_pothole_inspection.mp4`, `f=85` & `f=135`):**
   - **ROI-50%** locked onto the giant foreground pothole across **`330 / 340` frames (`97.06%`, `96.37%` in 3+ frame streaks)** vs Full-Frame's `70 / 340` (`20.59%`).
   - **Full-Frame** caught the **upper pothole (`y < 180`, `D40 0.33`)**, which **ROI-50% physically cannot see** due to the hard 50% crop boundary!
6. **False-Positive Examples Identified Visually:**
   - `highway_corridor.mp4`, `f=16` (Full `D40 0.26`) & `f=48` (ROI-50% `D40 0.31`): **motion-blurred roadside/passing motorcycle** misclassified as pothole for 1 frame each (`0.0%` consecutive persistence — 100% filtered by `TemporalValidator(min_consecutive_frames=3)`!).
   - `bad_road_15min.mp4` cabin segment, `f=1933` (ROI-50% `D00 0.37`): **bus cabin floorboard seam** misclassified as longitudinal crack (single frame, `0.0%` persistence).

---

## 5. Full-Frame vs. ROI-50% Real-Video Comparison

| Dimension | Full-Frame (`720×720`) | ROI-50% (`720×360` crop, mapped back) |
|---|---|---|
| **Speed on Real MP4s** | `95–160 FPS` | **`150–244 FPS`** (`1.35×–1.58×` faster; crop = `0.001–0.002 ms`) |
| **Foreground Pothole Persistence (`inspection`)** | `20.6%` frames (`61.4%` 3+ streak) | **`97.1%` frames (`96.4%` 3+ streak)** |
| **Upper-Frame Defect Visibility (`y < h/2`)** | **Preserved** (caught upper pothole `f=135`) | **Blind** (hard horizontal crop at `h/2`) |
| **Crack Sensitivity (`rad_pothole_dashcam`)** | Lower (`2` D00, `3` D20) | Higher (`21` D00, `7` D20; lower avg persistence `40.9%`) |
| **False Alarms (Clean Traffic / Cabin)** | Very low (`1` bike FP, `0` cabin FP) | Very low (`2` bike/road FPs, `1` cabin FP; `0%` persistence) |
| **Nested Duplicate Boxes (`IoU < 0.50`)** | None seen in inspected frames | `1` seen (`rad_pothole_dashcam f=6`: `D40 0.52 + 0.26`) |

---

## 6. Known Limitations

1. **Qualitative Only (No Ground-Truth Boxes):** Zero precision, recall, or mAP reported for these MP4 videos.
2. **Stock & Cabin Footage:** `road_pothole_inspection.mp4` has an `iStock` watermark and extreme close-up angle; `bad_road_15min.mp4` frame range `1800–2099` turned out to be interior cabin footage (more exterior road frames inside `bad_road_15min.mp4` can be sampled if needed).
3. **No Temporal Tracking/NMS Containment Applied:** Raw per-frame YOLO output was evaluated directly to isolate model behavior; production Edge adds `ByteTrack` + `TemporalValidator` + `RoadSegmenter` (which will filter out 100% of the single-frame motorcycle & floorboard FPs!).
4. **Hard 50% Crop Trade-off:** Real buses pitch/climb slopes and mount cameras at varying heights; a hard 50% crop risks missing distant potholes or uphill defects unless calibrated per camera or softened (e.g., bottom-60%/70% ROI or dynamic horizon from `RoadSegmenter`).
5. **Unchanged Production State:** Neither checkpoint has been promoted to `models/road_damage.pt`.

---

## 7. Artifacts Generated (`models/runs/rdd2022_video_eval/` — Gitignored)

- Structured logs: `video_eval_summary.json`, `video_eval_detections.csv` (`473` detections), `../rdd2022_video_eval.log`
- Per-video folders (`rad_pothole_dashcam/`, `road_pothole_inspection/`, `highway_corridor/`, `bad_road_15min_sample/`):
  - `<video>_full.mp4` (Full-Frame annotated)
  - `<video>_roi50.mp4` (ROI-50% mapped-back annotated + cyan ROI line)
  - `<video>_side_by_side.mp4` (synchronized side-by-side comparison)
  - `sample_frames/*.jpg` (periodic + top-activity + top-disagreement side-by-side frames)
- Evaluation script: `scripts/eval_rdd2022_real_videos.py`

---

## 8. Suitability Assessment & Next-Step Options (NO Auto-Promotion)

- **Are these checkpoints suitable for further controlled testing?** **YES — BOTH clearly show genuine road-damage detection capability on real Indian dashcam video**, a dramatic leap over RAD `exp02` (`0` hits `@ conf>=0.50` → clean `D40 0.52` hit on real pothole + near-zero persistent FPs on `750` corridor frames!).
- **Recommended Choice for Next Controlled Iteration:**
  1. **Option A (Recommended Best Accuracy/Safety Balance):** Train a **longer (`60–80` epoch) ROI-60% or Full-Frame** run (with `yolov8n.pt` or multi-country RDD2022 already in the local 13.26 GB zip) to push `mAP@50` above `0.50` while avoiding the hard 50% upper-pothole blind spot.
  2. **Option B (Interim Controlled Beta Integration):** Explicitly approve wiring **`rdd2022_roi50_3cls_640_30e/weights/best.pt`** (with `y_offset` ROI mapping, `conf >= 0.30` or containment suppression, + `TemporalValidator` 3-frame gate) into an **experimental/beta Edge test branch** — clearly labeled non-production (`mAP@50 = 0.3953`).
  3. **Option C:** First inspect the remaining exterior segments of `bad_road_15min.mp4` (40,519 frames) before deciding on Option A vs B.

**Stopped cleanly after evaluation. No weights promoted and no additional training started.**
