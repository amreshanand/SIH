# ML Experiments & Evaluation Summary

> **Purpose:** Verified summary of controlled detection and Edge-validation experiments (no invented metrics).  
> **Primary JSON:** `models/runs/rdd2022_30e_comparative_test_eval.json`  
> **Detailed Reports:** [`../../project-tracker/reports/RDD2022_30E_COMPARATIVE_EVALUATION.md`](../../project-tracker/reports/RDD2022_30E_COMPARATIVE_EVALUATION.md) · [`../../project-tracker/reports/EDGE_CONFIDENCE_FUSION_PHASE3.md`](../../project-tracker/reports/EDGE_CONFIDENCE_FUSION_PHASE3.md)

## 1. Detection Experiments (`YOLOv8n`, Apple M4 MPS)

| Run | Dataset | Ep | Best Ep | Val `mAP@50` | Test `mAP@50` (`720×720`) | Test `mAP@50-95` | Per-Class Test `mAP@50` | Speed | Promoted? |
|---|---|---:|---:|---:|---:|---:|---|---|---|
| `exp01_yolov8n_rad_640_15e` | `rad_dataset` (6-cls) | 15 | 8 | `0.2112` | `0.1892` | — | `RoadDamages = 0.0494` | `82.4 FPS` | No |
| `exp02_rad_roaddamages_1cls` | `rad_dataset` (1-cls) | 25 | 20 | `0.0863` | `0.0687` | — | `RoadDamages = 0.0687` | `63.1 FPS` | No |
| **Exp A `rdd2022_full_3cls_640_30e`** | RDD2022 full (3-cls) | 30 | 30 | `0.3755` | **`0.3830`** | `0.1565` | `D00=0.2452, D20=0.5491, D40=0.3548` | `110.2 FPS` | **No** |
| **Exp B `rdd2022_roi50_3cls_640_30e`** | RDD2022 roi50 (3-cls) | 30 | 30 | `0.4016` *(crop)* | **`0.3953`** *(mapped)* | **`0.1611`** | `D00=0.2866, D20=0.5266, D40=0.3727` | **`197.4 FPS`** | **No (best so far)** |

### Key Takeaways
- **Neither 30-epoch run plateaued** (both peaked at epoch 30/30).
- `RDD2022` `roi50` beats `RAD exp02` on potholes (`D40`) by **`5.4×`** (`0.3727` vs `0.0687`) and runs **`1.79×` faster** than Full-Frame (`197.4` vs `110.2 FPS`).
- Bottom-50% ROI slightly clips `D20` alligator cracks crossing `y=360` (`0.5266` vs `0.5491`). A softer bottom-60% ROI or multi-country RDD2022 expansion is recommended **after separate training approval**.

## 2. Edge Phase 3 Confidence Fusion A/B (`EDGE_CONFIDENCE_FUSION_PHASE3.md`)
- On `rad_pothole_dashcam.mp4` (`12 FPS`), opt-in `time_aware` `TemporalValidator` + `time_aware` `ConfidenceFusionEngine` moved genuine pothole tracks above the unchanged `60.0` gate (`69.10` full / `62.67` roi50, `HUMAN_REVIEW`) with `0` corridor FPs.
- Single-frame RDD2022 audit shows 68–72% of true detections sit below `0.60` raw confidence — labeled video-sequence ground truth is needed before recalibrating fusion weights/thresholds.
- Production defaults remain `legacy_frames` (`60.0 / 80.0`).

## 3. Do Not Cite Warning
- `benchmarks/reports/evaluation_report.json` (`100%` precision/recall) is generated from **synthetic `InferenceResult` fixtures** and must **never** be cited as real accuracy.
- Offline classification reports for MobileNetV3 `V1–V4` live inside [`../../models/classification/`](../../models/classification/).
