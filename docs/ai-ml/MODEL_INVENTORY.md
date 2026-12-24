# Model Inventory

> **Purpose:** Honest catalog of active, unpromoted, and missing AI/ML models on disk.  
> **Last Verified:** `2026-12-24` (`15` `.pt` files verified on disk; `models/road_damage.pt` intentionally absent).  
> **Detailed History:** [`../../project-tracker/AI_MODEL_INVENTORY.md`](../../project-tracker/AI_MODEL_INVENTORY.md) · [`../audits/2026-12-24/07_ML_DATASET_MODEL_AUDIT.md`](../audits/2026-12-24/07_ML_DATASET_MODEL_AUDIT.md)

| Model | Path | Size | Role | Status | Evidence |
|---|---|---:|---|---|---|
| **YOLOv8n (COCO)** | `models/yolov8n.pt` | `6.3 MB` | Vehicle & person detection (80 COCO classes) | **ACTIVE / VERIFIED** | Live MPS: `94` dets / 10 frames, `21.7 ms` warm (`46.2 FPS`) on `rad_pothole_dashcam.mp4` |
| **Road Damage Detector** | `models/road_damage.pt` | — | Pothole / crack detection | **INTENTIONALLY ABSENT** | Best experimental run (`RDD2022` 30e `roi50`) hit `0.3953` test `mAP@50` (`D40 = 0.3727`), held below `0.50` gate |
| **RDD2022 30e Exp A (`full`)** | `models/runs/rdd2022_full_3cls_640_30e/weights/best.pt` | `6.2 MB` | 3-class road damage (`D00/D20/D40`) | EXPERIMENTAL (unpromoted) | Test `mAP@50 = 0.3830`, `110.2 FPS` MPS |
| **RDD2022 30e Exp B (`roi50`)** | `models/runs/rdd2022_roi50_3cls_640_30e/weights/best.pt` | `6.2 MB` | Bottom-50% ROI 3-class (`D00/D20/D40`) | EXPERIMENTAL (best so far) | Test `mAP@50 = 0.3953`, `197.4 FPS` MPS |
| **RAD `exp01` / `exp02` / smoke** | `models/runs/{smoke_*,exp01_*,exp02_*}/weights/` | `6.2 MB` ea. | Older `rad_dataset` experiments | SUPERSEDED / REJECTED | `exp02` test `mAP@50 = 0.0687` |
| **MobileNetV3 Classifiers V1–V4** | `models/classification/` | `0` `.pt` | Offline road-issue classification research | **WEIGHTS MISSING / UNWIRED** | V4 failed `DAMAGED_ROAD` recall gate (`49.09% < 65%`); 2 Edge tests fail on absent V2 `.pt` |
| **Missing Hazard Models** | — | — | Waterlogging, missing dividers, zebra crossings, signboards, license plates, hit-and-run, cabin crowd, illegal dumping | **NOT IMPLEMENTED** | Zero training datasets or deployed weights |

> **PPT Note:** Slide 3 lists **YOLOv11**, but active code and all experiments use **`YOLOv8n`**.
