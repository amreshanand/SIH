# UrbanSense AI — V3 Pre-Training Repository & RAD Dataset Audit

> **Phase:** Phase 1 Audit (`MODEL_V3_AUDIT.md`)  
> **Frozen V2 Baseline Preserved:** [road_issue_classifier_v2.pt](file:///Users/amresh/Desktop/SIH/models/classification/artifacts/v2/road_issue_classifier_v2.pt), [MODEL_V2_EVALUATION.json](file:///Users/amresh/Desktop/SIH/models/classification/MODEL_V2_EVALUATION.json), and `models/classification/reports/v2/` remain strictly untouched.

---

## 1. Audited Baseline & V2 Integration State

- **V2 Model (`v2.0.0`, `v2_mobilenetv3_large`, `T = 0.5861`):**
  - Held-out Kaggle Test (`n = 199`): `95.98%` Top-1 Accuracy, `0.8638` Macro-F1, `0.9507` Weighted-F1, ECE `0.0278`, Gated Coverage `98.99%`.
  - Weakest V2 class: `Damaged Road Issues` (`n = 12` test, `61` train groups) at `33.33%` recall (`0.5000` F1; `8/12` misclassified as `Pothole Issues`).
  - Zero-shot External RAD (`n = 174`, `valid + test`): `16.44%` raw pavement recall on `146` `RoadDamages`-only frames, **`119 / 146` (`81.51%`) falsely predicted as `Illegal Parking Issues`**.
- **Edge, Backend & Frontend Integration Inspected:**
  - [edge/inference/issue_classifier.py](file:///Users/amresh/Desktop/SIH/edge/inference/issue_classifier.py) loads `road_issue_classifier_v2.pt`, enforces temperature scaling + confidence (`0.55`) / margin (`0.15`) `OUT_OF_SCOPE` gating, and isolates the 4-class taxonomy from the 9-class YOLOv8 defect detector.
  - FastAPI (`POST /api/events`, `POST /api/issues/{id}/classification-review`, `GET /api/analytics/classification-summary`, `GET /api/system/models`) and Next.js (`/issues/[id]`, `/verification`, `/analytics`) expose `ClassificationEvidence` (`classification_json`).

---

## 2. Root-Cause Diagnosis of the V2 RGB Domain Collapse

Inspections on [train.csv](file:///Users/amresh/Desktop/SIH/models/classification/data/v2/splits/train.csv) and [src/train_v2.py](file:///Users/amresh/Desktop/SIH/models/classification/src/train_v2.py) revealed a mathematical flaw in V2's domain augmentation:

1. **100% Grayscale Pavement vs ~99% Color Signage/Parking:**
   - `Damaged Road Issues` (`61 / 61` train groups) and `Pothole Issues` (`382 / 382` train groups) are `100%` grayscale (`is_grayscale = True`, `R == G == B`).
   - `Broken Road Sign Issues` (`482 / 484` RGB) and `Illegal Parking Issues` (`30 / 31` RGB) are almost exclusively RGB color.
2. **Why `ColorJitter` + `RandomGrayscale(p=0.35)` Failed to Fix It:**
   - `torchvision.transforms.ColorJitter` scales saturation/hue multiplicatively. On a grayscale image where `R == G == B` (`S = 0`), `ColorJitter` outputs **`max |R - G| = 0.0` (`color_std = 0.0`)** every time.
   - `RandomGrayscale(p=0.35)` only converted color signs/parking into grayscale, while **0%** of Kaggle `Pothole` or `Damaged Road` images ever acquired non-zero RGB chromaticity!
   - Consequently, any wide RGB street scene with colored vehicles, trees, or billboards triggered chromatic features associated exclusively with `Illegal Parking Issues` (`119 / 146` RAD frames).

---

## 3. Forensic Audit of `data/rad_dataset/` & Other Local Assets

### 3.1 `data/rad_dataset/` (RAD — Road Anomaly Detection)
- **Raw Scale:** `2,878` frames across `162` unique source videos (`1920 x 1080` RGB JPEG, `rad_data.yaml`):
  - `train`: `1,965` frames (`113` unique videos) — `330` `RoadDamages` frames (`80` videos), `37` `SpeedBump` frames (`18` videos), `63` `UnsurfacedRoad` frames (`20` videos), `1,564` clean traffic/road frames (`HMV`/`LMV`/`Pedestrian`/empty).
  - `valid`: `533` frames (`24` unique videos) — `91` `RoadDamages`, `8` `SpeedBump`, `6` `UnsurfacedRoad`, `432` clean.
  - `test`: `380` frames (`25` unique videos) — `58` `RoadDamages`, `20` `SpeedBump`, `18` `UnsurfacedRoad`, `288` clean.
- **Anti-Leakage Verification (Observed):**
  - Cross-split shared source videos: **`0`** (all `162` source MP4 identifiers stay within a single split).
  - Cross-video / cross-split exact `dHash` collisions: **`0`**.
- **Corrupt / Truncated Files Detected:**
  - Exact `1` truncated JPEG in strict PIL load: `data/rad_dataset/train/images/16_10-07-2023_mp4-43_jpg.rf.6ddb28a2a6f16b64cc9a4322c89fd207.jpg` (`OSError: image file is truncated (39 bytes not processed)`). Excluded cleanly during V3 manifest generation.
- **Lighting, Color & BBox Geometry Statistics:**
  - **Resolution:** `100%` (`1920 x 1080`) RGB JPEG; `0` grayscale images (`min` per-pixel channel std `3.1`).
  - **Lighting:** Consistently overcast/daylight (`mean luma = 125–126.5`, `p5 = 105–110`, `p95 = 138.6–140.2`). **`0` frames `< 65` luma across all splits** (`1` frame `< 85` in `valid`). Therefore, true night/low-light field dashcam validation cannot be fabricated from RAD alone and is flagged as a missing data gap (synthetic low-light stress checks + Kaggle dark subset `luma < 85`, `n = 7` reported separately).
  - **RoadDamages BBox Scale:** Median `RoadDamages` YOLO bbox covers only **`0.86%`** (`0.0086` area fraction) of the full `1920 x 1080` frame (`374 / 680` train boxes `< 1%` of frame area), while `HMV/LMV` moving traffic co-occurs in most frames. Under `Resize(256) -> CenterCrop(224)`, small road cracks occupy only a few pixels unless full-frame domain adaptation and road-region scale augmentations are used.

### 3.2 Critical Label Compatibility Findings in RAD (Why No Naive 4-Class Relabeling Is Allowed)
RAD uses a **6-class YOLO detection taxonomy** (`0: HMV`, `1: LMV`, `2: Pedestrian`, `3: RoadDamages`, `4: SpeedBump`, `5: UnsurfacedRoad`):
1. `RoadDamages` (`class 3`) merges potholes, surface cracks, raveling, and patches into **one class**. Visual audit of `12` distinct `RAD train` videos (`audit_rad_train_roaddamages.png`) confirms the majority depict cracks/raveling (`Damaged Road Issues`), mixed with localized craters (`Pothole Issues`). It **cannot** be honestly hard-labeled as exclusively `Pothole` or `Damaged Road` without manual frame-by-frame sub-labeling.
2. `SpeedBump` (`class 4`) and `UnsurfacedRoad` (`class 5`) do **not** map to any V2 4-class category and represent **`OUT_OF_SCOPE` distractors**.
3. `HMV`/`LMV` in `RAD` are overwhelmingly **moving vehicles in active traffic**, NOT `Illegal Parking Issues`.
4. **Already-Evaluated Legacy Warning:** The `174` RAD `valid + test` frames (`RoadDamages` / `SpeedBump`) were already evaluated in `MODEL_V2_EVALUATION.json`; V3 therefore partitions **previously untouched `data/rad_dataset/train` videos (`113` videos)** into strictly disjoint **RAD V3 Train**, **RAD V3 Validation**, and a brand-new **Independent RAD V3 Final Test** set while also reporting `RAD_V2_LEGACY_174` separately for side-by-side V2-vs-V3 parity.

### 3.3 Other Local Repo Assets Audited
- `data/evidence/` (`1,582` `.webp` files, `320 x 240`): Edge output snapshots containing baked-in green/red YOLO bboxes and black HUD banners (`URBANSENSE AI | LIVE EDGE AI | TRACK: ...`), with no 4-class labels — excluded from ground-truth training/evaluation.
- `data/videos/bus_dashcam.f398.mp4.part` (`99 MB`): Incomplete `.part` video download — unusable.
