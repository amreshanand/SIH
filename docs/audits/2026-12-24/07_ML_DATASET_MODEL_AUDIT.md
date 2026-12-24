# 07 — ML, DATASET & MODEL AUDIT

- **Date:** `2026-12-24`
- **No new training or GPU-intensive jobs were started during this audit.**

## 1. Datasets Verified on Disk (`data/`)

| Directory | Disk Size | Source / License | Splits & Contents | Integrity Notes |
|---|---:|---|---|---|
| `data/rdd2022_raw/` | `13 GB` | Figshare `10.6084/m9.figshare.21431547.v1` (**strict `CC BY-SA 4.0` policy** adopted; Figshare API returned `license: null`, upstream GitHub `CC BY-SA 4.0`) | `RDD2022_released_through_CRDDC2022.zip` (`13,264,172,619` B, MD5 `b62bd51d...`) | Verified intact; gitignored (NOT `.dockerignore`d!) |
| `data/rdd2022_processed/` | `145 MB` | RDD2022 India subset (4-class `D00/D10/D20/D40`) | `5,392` tr / `1,157` val / `1,157` te (`720×720`) + `1,959` unlabeled official test; `6,831` valid boxes (`D00=1,555`, `D10=68`, `D20=2,021`, `D40=3,187`) | `0` corrupt, `0` XML errors, `0` cross-split SHA-256/cluster overlaps (`dHash<=4 + MAE<=8.0`). No video-ID metadata for sequence grouping. |
| `data/rdd2022_exp_full_3cls/` | `526 MB` | Derived 3-class (`D00/D20/D40`, `D10` excl.) | `5,392` / `1,157` / `1,157` (`1,009` test GT) | Used for Exp A |
| `data/rdd2022_exp_roi50_3cls/` | `436 MB` | Derived bottom-50% ROI (`720×360`) | `5,392` / `1,157` / `1,157` (`1` test GT box above `y=360`) | Used for Exp B |
| `data/rad_dataset/` | `673 MB` | RAD (`rohitsuresh15`) | `1,965` tr / `533` val / `380` te (`1920×1080`, 6 classes) | `0` cross-split leaks; `90%+` `RoadDamages` in bottom 30% (`yc med=0.87`) |
| `data/evidence/` | `29 MB` | Captured event JPEGs | `1,702` files | Active (unauth static mount!) |
| `data/videos/` + `frontend/public/videos/` | `99 MB` + public | Local demo MP4s (`rad_pothole_dashcam.mp4`, `highway_corridor.mp4`, etc.) | Unlabeled video clips | Qualitative eval only (no GT labels!) |

## 2. All `.pt` Checkpoints Verified on Disk (`15` Files)

- **Production Active (`models/yolov8n.pt`, `6.3 MB`):** COCO pretrained YOLOv8n (80 classes). **Live-verified on MPS** (`46.2 FPS` warm, `94` dets / 10 frames).
- **Production Road-Damage (`models/road_damage.pt`):** **INTENTIONALLY ABSENT / NOT PROMOTED.**
- **MobileNetV3 Classifiers (`V1–V4`):** **0 `.pt` weights on disk** (only offline reports in `models/classification/`).
- **Experimental Training Checkpoints (`models/runs/`, `470 MB`, 7 runs × `best.pt` + `last.pt`):**

| Experiment Run | Dataset | Epochs | Best Ep | Val `mAP@50` | Held-Out Test `mAP@50` (`720×720`) | Test `mAP@50-95` | Per-Class Test `mAP@50` | Speed | Status |
|---|---|---:|---:|---:|---:|---:|---|---|---|
| `smoke_yolov8n_mps` | `rad_dataset` (6-cls) | 1 | 1 | `0.0650` | — | — | `RoadDamages=0.0121` | `96.2 FPS` | Smoke only |
| `exp01_yolov8n_rad_640_15e` | `rad_dataset` (6-cls) | 15 | 8 | `0.2112` | `0.1892` | — | `RoadDamages=0.0494` | `82.4 FPS` | Superseded |
| `exp02_rad_roaddamages_1cls` | `rad_dataset` (1-cls) | 25 | 20 | `0.0863` | `0.0687` | — | `RoadDamages=0.0687` | `63.1 FPS` | Rejected |
| `smoke_rdd2022_full_3cls_640_1e` | RDD2022 full (3-cls) | 1 | 1 | `0.0320` | — | `0.0082` (val) | sanity only | — | Smoke PASS |
| `smoke_rdd2022_roi50_3cls_640_1e` | RDD2022 roi50 (3-cls) | 1 | 1 | — | — | — | sanity only | — | Smoke PASS |
| **`rdd2022_full_3cls_640_30e` (Exp A)** | RDD2022 full (3-cls) | **30** | **30** | `0.3755` | **`0.3830`** | `0.1565` | `D00=0.2452, D20=0.5491, D40=0.3548` | `110.2 FPS` | **Unpromoted** (`6.2 MB`) |
| **`rdd2022_roi50_3cls_640_30e` (Exp B)** | RDD2022 roi50 (3-cls) | **30** | **30** | `0.4016` *(crop)* | **`0.3953`** *(mapped)* | **`0.1611`** | `D00=0.2866, D20=0.5266, D40=0.3727` | **`197.4 FPS`** | **Best so far — unpromoted** (`6.2 MB`) |

*(Verified directly against `models/runs/rdd2022_30e_comparative_test_eval.json` and `results.csv` last-5-epoch logs on `2026-12-24`!)*

## 3. Critical Scientific Notes

1. **Neither 30e model has plateaued:** Both Exp A and Exp B hit best fitness at **epoch 30/30** (`val/box_loss` & `cls_loss` still dropping).
2. **ROI-50% clips `D20` alligator cracks crossing `y=360`**, explaining Full-Frame's edge on `D20` (`0.5491` vs `0.5266`). A softer **bottom-60% ROI** or full-frame multi-country RDD2022 dataset (already inside the 13 GB zip!) is worth testing **after explicit training approval**.
3. **Phase 3 Confidence Fusion A/B (`EDGE_CONFIDENCE_FUSION_PHASE3.md`):** On `rad_pothole_dashcam` (`12 FPS`), `time_aware` TV + `time_aware` Fusion promoted genuine pothole tracks across the unchanged `60.0` gate (`69.10` full / `62.67` roi50) with `0` corridor FPs; however, 68–72% of true single-frame RDD2022 detections sit below raw `0.60` confidence, requiring **event-level labeled video GT** before recalibrating fusion weights/thresholds.
4. **Warning — fake benchmark artifact:** `benchmarks/reports/evaluation_report.json` (`100%` precision/recall) is generated from **synthetic `InferenceResult` objects** and MUST NEVER be cited to SIH judges.
5. **Missing defect classes (0 data, 0 weights):** waterlogging, missing dividers, zebra crossings, traffic signboards (no `.pt`), license-plate bbox detector, hit-and-run, cabin crowd, illegal dumping.
