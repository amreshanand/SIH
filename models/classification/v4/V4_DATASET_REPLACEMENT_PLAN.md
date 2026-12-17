# UrbanSense AI — V4 Dataset Replacement & Fresh Video Sourcing Plan

> **Mandate:** Retire old `data/rad_dataset/` (`162` videos) and Kaggle V1/V2 (`6,113` mostly-grayscale images) from V4 training and evaluation. Source fresh, permitted, open-licensed (`CC BY 4.0` / `CC BY-SA 4.0` / `CC0`) videos and multi-domain infrastructure data strictly without bypassing auth or paywalls.

---

## 1. Source Evaluation Table (Permitted Open Sources Evaluated)

| Source Name | URL / Identifier | License | Region | Media Type & Specs | Conditions Covered | Target V4 Classes | Suitability | Decision & Reason |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :---: | :--- |
| **Indian Traffic Sign & Hump GoPro Videos** (`Mendeley yj5gyjjwrs`) | `https://data.mendeley.com/datasets/yj5gyjjwrs/1` | `CC BY 4.0` | **Bangalore, India** | Raw `.MP4` dashcam/GoPro (4K / 24fps, 16 videos across 20–85 km/h) | Intact Indian asphalt, **speed humps/breakers**, pedestrian crossings, trees, shadows, Indian traffic signs, motion blur | `CLEAN_ROAD` (humps, clean road, shadows, traffic) | **9.5/10** | **INCLUDE (Subset of distinct videos)** — authentic fresh Indian `.MP4` dashcam footage directly answering V3's speed-breaker & clean-road FP gap. |
| **Front & Rear Dashcam + Water/Dry Potholes** (`Mendeley tp95cdvgm8`) | `https://data.mendeley.com/datasets/tp95cdvgm8` | `CC BY 4.0` | Outdoor Public Roads | `Dashcam-Front.mp4` (`96 MB`), `Dashcam-Rear.mp4` (`93 MB`) + annotated dry/wet frames | **Dry & water-filled potholes**, wet reflections, clean normal road segments in MP4 video | `POTHOLE`, `CLEAN_ROAD` | **9.0/10** | **INCLUDE** — fresh raw `.MP4` dashcam videos + wet/dry pothole annotations. |
| **Indian Unmarked Rural/Suburban Dashcam (`ZEN[15869374]`)** | `https://zenodo.org/records/15869374` | `CC BY 4.0` | **India** | Dashcam frame sequences (`96.51 MB`, daylight to late evening) | Indian unmarked roads, dust, roadside vegetation, **daylight & late-evening low light** | `CLEAN_ROAD` (diverse Indian lighting & edges) | **8.5/10** | **INCLUDE (if archive extracts cleanly)** — fresh Indian dashcam frames with daylight & low-light coverage. |
| **RoadDefects-ISeg (`ZEN[17194814]`)** | `https://zenodo.org/records/17194814` | `CC BY 4.0` | Multi-region | `1,000` annotated YOLO images (`97.92 MB`) | Cracks, potholes, intact lane markings, **intact speed breakers** | `POTHOLE`, `DAMAGED_ROAD`, `CLEAN_ROAD` | **9.0/10** | **INCLUDE** — balanced 250/class YOLO detections separating cracks, potholes, lanes, and speed breakers. |
| **BD-RoadDamage (`Mendeley rdmgxzcfsz`)** | `https://data.mendeley.com/datasets/rdmgxzcfsz` | `CC BY 4.0` | **Bangladesh (South Asia)** | `~144 MB` road surface RGB images | Cracks, deteriorated South Asian asphalt, potholes | `DAMAGED_ROAD`, `POTHOLE` | **8.5/10** | **INCLUDE** — South Asian RGB asphalt texture closest to Indian streets. |
| **RDD2022 (`ZEN[15244085]`)** | `https://zenodo.org/records/15244085` | `CC BY 4.0` | **India** + Japan/Czech | Multi-country road damage YOLO/VOC (`339.18 MB`) | `D00/D10/D20` cracks vs `D40` potholes + smartphone/dashcam perspective | `DAMAGED_ROAD`, `POTHOLE` | **9.0/10** | **INCLUDE** — canonical crack vs pothole separation (`India` subset prioritized). |
| **Object-Centric TrafficSigns (`ZEN[22052437]`)** | `https://zenodo.org/records/22052437` | `CC BY 4.0` | Diverse Street Scenes | Annotated YOLO crops/scenes (`382.7 MB`) | Intact vs **`Damaged Traffic Sign`** | `BROKEN_ROAD_SIGN`, `CLEAN_ROAD` | **8.5/10** | **INCLUDE** — open CC BY 4.0 replacement for Kaggle broken signs. |
| **Wikimedia Commons Street Videos & Verified Sign/Parking Media** | `commons.wikimedia.org` (`Category:Illegal_parking`, `Category:Damaged_road_signs`, `Street in Mumbai (video)`, `Pothole.ogv`) | `CC0` / `CC BY` / `CC BY-SA` | **India (Mumbai, Hyderabad, Kolkata, Delhi)** + Global | Street videos (`.webm`/`.ogv`) + high-res photos | Real Indian street driving video (`Mumbai`), **illegal parking** (Hyderabad bicycle lane, sidewalks, no-parking zones), **damaged road signs** (bent, rusted, impact holes) | `ILLEGAL_PARKING`, `BROKEN_ROAD_SIGN`, `CLEAN_ROAD`, `POTHOLE` | **8.0/10** | **INCLUDE (Verified Subset)** — provides open-licensed `ILLEGAL_PARKING` & Mumbai `.webm` footage unavailable in academic pothole datasets. |
| **Existing `data/rad_dataset/` & Kaggle V1/V2 (`data/raw/`)** | Local historical dirs | Research | India / Kaggle | `2,878` RAD frames + `6,113` Kaggle images | Previously used for V1/V2/V3 | — | N/A | **EXCLUDE FROM ACTIVE V4** — preserved in archive only for historical/baseline reference. |
| **Roboflow Universe Exports (`illegal-parking`, etc.)** | `universe.roboflow.com` | `CC BY 4.0` | Mixed | Requires interactive auth / API key | Illegal parking / damaged signs | — | N/A | **REJECT (Auth Barrier)** — skipped to avoid auth/scraping bypass. |

---

## 2. Strict Isolation Guarantee (`models/classification/data/v4/`)

- Active V4 workspace layout:
  - `models/classification/data/v4/raw_videos/` (downloaded `.mp4` / `.webm` / `.ogv` + open datasets)
  - `models/classification/data/v4/extracted_frames/` (deduplicated frames tagged by `video_id`)
  - `models/classification/data/v4/roi_crops/` (YOLO / road-band ROI crops alongside full frames)
  - `models/classification/data/v4/clean_road/`, `defects/`, `rejected/`
  - `models/classification/data/v4/splits/` (`train.csv`, `val.csv`, `test.csv`)
  - `models/classification/data/v4/V4_DATASET_MANIFEST.json`
- Every V4 training & evaluation script reads **strictly** from `models/classification/data/v4/V4_DATASET_MANIFEST.json` and asserts at startup that **0 paths** reference `data/rad_dataset` or `models/classification/data/raw` or `models/classification/data/v2`.
