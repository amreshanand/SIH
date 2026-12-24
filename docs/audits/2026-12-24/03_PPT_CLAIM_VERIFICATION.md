# 03 — PPT CLAIM VERIFICATION MATRIX

- **Source Inspected:** `doc/SIHPresentation_SINGULARITY.pptx (1).pdf` (**8 pages** — pages 1–6 numbered SIH slides; page 7 alternate Slide 2 diagram; page 8 Mitigation Strategy box corresponding to blank Slide 4 box)
- **Visual & Text Verification:** All 8 pages inspected directly as rendered images and extracted text on `2026-12-24`.
- **Deleted Baseline Note:** `doc/SIHPresentation_SINGULARITY 01.pdf` (`13,425,577` bytes) is deleted in the working tree but retained in Git HEAD (`986b053`).

## Page-by-Page Verification

| Page | PPT Claim | Verification Status | Direct Code / Test Evidence | Discrepancy / Action Required |
|---|---|---|---|---|
| **P1** | `SIH26124`, Title, `SINGULARITY`, Software, `Fitness & Sports`, `Team ID -` | `PARTIALLY IMPLEMENTED` | Matches official PS text file | **`Team ID` is blank** on Title slide — fill before submission. |
| **P2 / P7** | Existing bus cameras + GPS → Edge AI → defects/waterlogging/vehicles/congestion → central GIS alerts | `PARTIALLY IMPLEMENTED` | Live `yolov8n.pt` + GPS provenance + GIS + WS alerts verified | `road_damage.pt` unpromoted; waterlogging/dividers/crossings missing; GPS simulated locally. |
| **P3** | **YOLOv11** object detection | **`NOT IMPLEMENTED` (mismatch)** | Code & weights use **`YOLOv8n`** (`models/yolov8n.pt`, `ultralytics==8.4.254`) | Update slide to `YOLOv8n` (or train & integrate YOLOv11). |
| **P3** | **ByteTrack** tracking | `PARTIALLY IMPLEMENTED` | `ByteTrackEngine` verified via IoU fallback (`task-102` logs `ByteTrack not available — using IoU matcher`) | Install `byte_tracker` / Ultralytics built-in tracker or clarify IoU fallback. |
| **P3** | **PaddleOCR** plate extraction | `PARTIALLY IMPLEMENTED` | `edge/ocr/provider.py` exists; `OCR_ENABLED=false`; `paddleocr` commented out in `edge/requirements-ml.txt`; `.env` has `OCR_PROVIDER=easyocr` | Align `.env` & ML reqs; add plate bbox detector before OCR. |
| **P3** | Multi-frame temporal validation | **`VERIFIED`** | `TemporalValidator` + `EventEngine` + `ConfidenceFusionEngine` (`edge/tests` `100/102`) | Default `legacy_frames` penalizes 12 FPS; `time_aware` ready opt-in. |
| **P3** | Evidence generation (Image + GPS + Severity) | **`VERIFIED`** | `EvidenceCapture` + `POST /api/evidence` + `data/evidence/` (`1,702` files) | Add auth on static `/data/evidence` serving. |
| **P3** | Event upload queue (4G/5G) offline/auto-sync | **`VERIFIED`** | `EventUploadQueue` disk JSON (`data/events_queue.json`, `75 KB`), retry/backoff | Test over live 4G/5G cellular link; consider encrypting queue if sensitive. |
| **P3** | FastAPI + JWT Auth + WebSockets | **`VERIFIED`** | `151/152` BE pytest; `10/10` unauth guards `401`; first-frame WS auth | Gate `GET /api/incidents` & `/data/evidence`. |
| **P3** | PostgreSQL | **`VERIFIED`** *(non-PostGIS)* | PostgreSQL `16.16`, 20 tables @ `a1b2c3d4e5f6` | PostGIS extension absent locally; `postgis.yml` not yet executed. |
| **P3** | Next.js 16 + React + Tailwind + Leaflet + Recharts | **`VERIFIED`** | `next build 22/22`, `23/23` unit, `5/5` Playwright Chromium E2E | Fix 10 ESLint errors so CI passes. |
| **P3** | **Docker** & Git/GitHub | `PARTIALLY IMPLEMENTED` | Dockerfiles/Compose/CI YAML valid; GitHub repo synced (`986b053`) | **Docker absent locally**; `.dockerignore` missing 14.8 GB dataset exclusions; both BE & FE CI lint jobs fail! |
| **P3** | Departments: **Road Maint., Sanitation, Electrical, Water** | `PARTIALLY IMPLEMENTED` | `issue_service.py` routes `ROAD_MAINTENANCE`, `DRAINAGE`, `TRAFFIC_INFRASTRUCTURE`, `TRAFFIC_POLICE` | No `SANITATION` or `ELECTRICAL` department/models. |
| **P3 / P5** | Multi-bus verification (`Yes→Reopen / No→Resolved`) | **`VERIFIED`** *(backend/test)* | `verification_service.py` + `test_verification.py` (`7/7`) | Validate with 2+ physical buses. |
| **P4 / P8** | Feasibility, Challenges & Mitigation (augmentation, stabilization, lightweight models, local queue, encryption) | `PARTIALLY IMPLEMENTED` | `FrameStabilizer`, local queue, YOLOv8n (`6.3 MB`), TLS-ready Render exist | **Formatting defect:** Slide 4 Mitigation box is completely **empty** (content stranded on Page 8). Local queue & JPEGs are unencrypted; JWT in `localStorage`. |
| **P5** | Congestion-weighted repair prioritization | **`VERIFIED`** *(code/test)* | `_compute_repair_priority()` in `issue_service.py` | Validate with real congestion field logs. |
| **P5** | **Cabin overcrowding detection** | **`NOT IMPLEMENTED`** | Zero cabin person-counting model (demo simulation gated off) | Remove from PPT or implement real cabin YOLO count model. |
| **P5** | **Illegal dumping detection** | **`NOT IMPLEMENTED`** | Zero dataset, model, class, or `SANITATION` department | Remove from PPT or scope as future work. |
| **P6** | Research references (LSTM & RF, Sensors 2024, Improved YOLOv8s, JCSSR) | `PLANNED` *(reference only)* | Zero LSTM / Random Forest code; `YOLOv8s` rejected (`6.7 FPS` CPU) | Explicitly frame as literature review (not implemented stack). |

## Mandatory Discrepancy Checks

1. **`100m` vs `500m` Road Chunking:** Current 8-page PDF does **not** mention either `100m` or `500m` nor PostGIS LineString map-matching (those originate in Master Context `~100m` and code `500m`). `500m` is implemented across backend, DB, and frontend UI; `chunk_size_m` is configurable for `100m`.
2. **YOLOv11 vs YOLOv8n:** PPT explicitly shows Ultralytics **YOLOv11** logo twice on Slide 3; codebase uses **`YOLOv8n`**.
3. **MongoDB:** **Zero references** in codebase — PostgreSQL is used consistently.
4. **Offline Field Survey Claims:** No field survey dataset/report exists in the repo; local datasets are public `rad_dataset` and `RDD2022` India.
