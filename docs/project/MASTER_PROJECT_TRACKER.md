# SINGULARITY_MASTER_PROJECT_TRACKER

> **Permanent Centralized Project Tracker — Created by Comprehensive Technical Audit (`2026-12-24`)**
> Preserves all historical trackers inside `project-tracker/` untouched. Full audit evidence lives under [`../audits/2026-12-24/`](../audits/2026-12-24/00_EXECUTIVE_SUMMARY.md).
>
> **Task Lifecycle:** `NOT STARTED` → `IN PROGRESS` → `BLOCKED` → `TESTING` → `VERIFIED` → `COMPLETED`

---

## 1. Project Identity
- **Team:** SINGULARITY (`Team ID`: **TBD** — blank on PPT Slide 1)
- **Platform Name:** UrbanSense AI
- **Competition:** Smart India Hackathon 2026 (`SIH26124` — Bharat Electronics Limited, Software, Fitness & Sports)
- **Title:** AI-Powered Mobile Urban Intelligence Platform Using Public Transport Fleet
- **Repository Root:** `/Users/arpit/Desktop/SIH/SIH`
- **Last Verified Date:** `2026-12-24`
- **Last Verified Git Commit:** `main` @ `986b053` (+ 30 modified files, 28 untracked files preserved untouched)

## 2. Official SIH Requirements (`N = 22`)
- **VERIFIED (SW/pretrained COCO):** `6/22` (`27.3%`) — `OR-09`, `OR-15`, `OR-16`, `OR-18`, `OR-19`, `OR-22`
- **PARTIALLY IMPLEMENTED:** `10/22` (`45.5%`) — `OR-01`, `OR-02`, `OR-07`, `OR-08`, `OR-10`, `OR-11`, `OR-12`, `OR-14`, `OR-20`, `OR-21`
- **BLOCKED:** `3/22` (`13.6%`) — `OR-03` (potholes), `OR-04` (damaged roads), `OR-17` (PostGIS runtime)
- **NOT IMPLEMENTED:** `3/22` (`13.6%`) — `OR-05` (missing dividers), `OR-06` (zebra crossings), `OR-13` (hit-and-run)
- **Weighted Software Score:** `11.75 / 22` (`53.4%`) | **Strict HW + Prod Defect Model:** `0 / 22` (`0.0%`)
- Full matrix: [`../audits/2026-12-24/02_SIH_REQUIREMENT_COMPLIANCE.md`](../audits/2026-12-24/02_SIH_REQUIREMENT_COMPLIANCE.md) & [`../audits/2026-12-24/compliance_matrix.json`](../audits/2026-12-24/compliance_matrix.json)

## 3. Submitted PPT Claims (`SIHPresentation_SINGULARITY.pptx (1).pdf` — 8 Pages)
- **Key Verified:** Edge pipeline architecture, multi-frame temporal validation, evidence generation, offline queue, FastAPI/JWT/WS, PostgreSQL (non-PostGIS), Next.js 16/Leaflet/Recharts, multi-bus verification, congestion-weighted repair priority.
- **Key Mismatches / Unbuilt:** `YOLOv11` claimed vs **`YOLOv8n`** implemented; Slide 4 Mitigation box is **blank** (text on Page 8); `Team ID` blank; **cabin overcrowding** & **illegal dumping** not implemented; `SANITATION` & `ELECTRICAL` departments missing; Page 6 LSTM/Random Forest references are literature only.
- Full matrix: [`../audits/2026-12-24/03_PPT_CLAIM_VERIFICATION.md`](../audits/2026-12-24/03_PPT_CLAIM_VERIFICATION.md)

## 4. Verified Architecture & Technology Stack
- **Frontend:** Next.js `16.3.3`, React `19.2.8`, TypeScript `5.9.3`, Tailwind v4, Leaflet `1.9.4`, Recharts `3.10.1`, Playwright (`react-leaflet` unused).
- **Backend:** Python `3.12.16`, FastAPI `0.168.3`, Pydantic `2.14.4`, SQLAlchemy `2.1.10`, Alembic `1.20.1`, `asyncpg`, `psycopg2-binary`, PyJWT `2.15.1`, `bcrypt` `5.1.0` (`python-jose`, `passlib`, `geoalchemy2` unused).
- **Database / GIS:** Homebrew PostgreSQL `16.16` (20 tables @ `a1b2c3d4e5f6`, **no PostGIS locally** → Haversine fallback). Zero MongoDB references.
- **Edge AI / CV:** PyTorch `2.16.0` (Apple M4 **MPS: True**), Ultralytics `8.4.254`, OpenCV `4.11.0.86`, NumPy `1.26.4`, Pillow `10.4.0`, `psutil` `7.2.2` (`byte_tracker`, `paddleocr`, `easyocr` absent).
- **Infra:** GitHub Actions (`ci.yml`, untracked `postgis.yml`), Docker Compose / 3 Dockerfiles, `render.yaml` (**Docker CLI absent locally**).

## 5. Status Breakdown by Functionality
- **Completed / Verified (Software Scope):** Auth/RBAC/edge-key isolation (`10/10` live `401`), WS first-frame auth, binary evidence upload validation, issue lifecycle & multi-bus verification, 500m chunk service & API, XSS-safe Leaflet map + heatmap + analytics, `yolov8n.pt` live MPS vehicle/person detection (`46.2 FPS` warm), M2 COCO E2E, Playwright `5/5`, `traffic_service.py` fake-default fix, Phase 2/3 opt-in fusion & temporal validation.
- **Partially Completed:** Multi-camera RTSP worker pool, traffic density calibration, pedestrian risk & rash driving calibration, ByteTrack native pkg, PaddleOCR + plate bbox detector, OD/route delay analytics, Docker/Render deployment.
- **Mocked / Demo-Gated:** `frontend/app/fleet/page.tsx:139–142` (`Math.random()` demo ping button); `DEMO_MODE`-gated continuous sensing endpoints; `benchmarks/reports/evaluation_report.json` (synthetic — **do not cite**).
- **Missing:** Missing road dividers, missing/damaged zebra crossings, hit-and-run investigation, waterlogging model, signboard `.pt`, cabin overcrowding, illegal dumping.

## 6. Known Bugs & Security Issues
- **P0:** `AUD-001` `.dockerignore` leaks **14.8 GB** datasets into Docker images; `AUD-002` Backend Ruff fails CI (`499` err); `AUD-003` Frontend ESLint fails CI (`10` err); `AUD-004` `/data/evidence` unauthenticated static mount (`200` unauth); `BUG-001` `models/road_damage.pt` unpromoted; `BUG-009` PostGIS unavailable locally.
- **P1:** `AUD-005` `echo=settings.debug` 136 KB bulk-insert stdout stall; `AUD-006` public `GET /api/incidents`; `AUD-007` `torch.load(weights_only=False)` monkeypatch; `AUD-008` `edge/docker-entrypoint.sh` hard-fails on absent `road_damage.pt`; `AUD-009` `edge` mounts full `.env` in Compose; `AUD-010` Render free Postgres/ephemeral disk; `AUD-011` `fleet` random ping; `AUD-012` noisy Edge cooldown (36 incidents in 30s); `BUG-008` JWT in `localStorage`.
- Full list: [`../audits/2026-12-24/12_BUGS_AND_RISKS.md`](../audits/2026-12-24/12_BUGS_AND_RISKS.md)

## 7. Dataset, Model & Experiment Status
- **`data/rdd2022_raw/` (13 GB):** Intact Figshare zip (MD5 `b62bd51d...`), strict `CC BY-SA 4.0` policy adopted.
- **`data/rdd2022_processed/` (145 MB):** India 4-class (`D00/D10/D20/D40`), `7,706` labeled + `1,959` unlabeled test, `0` corrupt/leaks.
- **`models/yolov8n.pt` (6.3 MB):** Active COCO pretrained (`46.2 FPS` warm MPS).
- **`models/road_damage.pt`:** **ABSENT / UNPROMOTED.**
- **RDD2022 30e Exp A (`full`):** Held-out test `mAP@50 = 0.3830`, `D40=0.3548`, `D20=0.5491`, `D00=0.2452` (`110.2 FPS`). Best @ ep 30.
- **RDD2022 30e Exp B (`roi50`):** Held-out test `mAP@50 = 0.3953`, `D40=0.3727`, `D20=0.5266`, `D00=0.2866` (`197.4 FPS`). Best @ ep 30.
- **Training Gate:** **NO new expensive training permitted without explicit separate user approval.**

## 8. Database, Integration & Deployment Status
- **DB:** PostgreSQL `16.16`, `urbansense` @ `a1b2c3d4e5f6` (20 tables; `events=37`, `incidents=36`, `buses=1`, `road_chunks=0` lazy).
- **Integration:** Live `:3000` (`18/18` HTTP `200`), temp `:8012` (`100%` GET `200`, `10/10` unauth `401`), M2 COCO E2E PASS, Playwright `5/5` PASS.
- **Deployment:** YAML `6/6` valid; Docker absent locally; CI fails BE+FE lint; `postgis.yml` untracked/unrun.

## 9. Latest Test Results (`2026-12-24`)
| Suite | Result | Exit |
|---|---|---:|
| Backend `pytest` (`urbansense_test`) | `151 passed, 1 skipped` (PostGIS) | `0` |
| Edge `pytest` (all 11 files) | `100 passed, 2 failed` (missing V2/V3 `.pt`) | `1` |
| Frontend Unit (CI tsc+node cmd) | `23 passed, 0 failed` | `0` |
| Frontend Playwright E2E | `5 passed, 0 failed` (`22.0s`) | `0` |
| Frontend `tsc --noEmit` / `next build` | `0` err / `22/22` routes | `0` / `0` |
| Frontend `eslint` | `10 errors, 6 warnings` | `1` |
| Backend Ruff (CI cmd) | `499 errors` (`343` autofixable) | `1` |
| Edge Ruff (CI core rules) | `All checks passed!` | `0` |

## 10. Pending Prioritized Tasks (`IMP-01` – `IMP-10` Next 10)
| Task | Priority | Status | Description |
|---|---|---|---|
| `IMP-01` | P0 | `NOT STARTED` | Add `data/rdd2022_*/`, `data/rad_dataset/`, `data/evidence/*.jpg` to `.dockerignore` |
| `IMP-02` | P0 | `NOT STARTED` | Fix Backend Ruff (`499` err) & Frontend ESLint (`10` err) so CI is green |
| `IMP-03` | P0 | `NOT STARTED` | Authenticate `/data/evidence` & gate `GET /api/incidents` |
| `IMP-04` | P0 | `BLOCKED` | Commit & run `.github/workflows/postgis.yml` on GitHub Actions |
| `IMP-05` | P0 | `BLOCKED` | Obtain approval & advance RDD2022 road-defect model to `mAP@50 >= 0.50` / promotion decision |
| `IMP-06` | P1 | `NOT STARTED` | Replace `echo=settings.debug` with `SQL_ECHO` flag, move chunk seed out of GET, clean missing-weight traceback |
| `IMP-07` | P1 | `NOT STARTED` | Calibrate pedestrian-risk & rash-driving heuristics / cooldown |
| `IMP-08` | P1 | `NOT STARTED` | Fix PPT (`YOLOv8n`, `Team ID`, Slide 4 Mitigation box, scope cabin crowd/dumping) & approve `500m` ADR |
| `IMP-09` | P1 | `NOT STARTED` | Scope Edge Compose env (remove full `.env`), add `ALLOW_DEGRADED_EDGE`, plan Render persistent storage |
| `IMP-10` | P1 | `NOT STARTED` | Add plate bbox detector & enable PaddleOCR evaluation |

## 11. Important Project Decisions & Discrepancies
- **Training Gate Decision:** RDD2022 India preparation approved; **new expensive training requires separate explicit approval**.
- **Chunking Discrepancy:** Master Context `~100m` vs Code/DB/UI `500m` (206 chunks) vs PPT (unstated). **Recommendation:** standardize on **`500m`** officially (`chunk_size_m=100` remains configurable).
- **Model Naming Discrepancy:** PPT Slide 3 claims `YOLOv11`; code/runs use **`YOLOv8n`**.
- **Presentation File Change:** `doc/SIHPresentation_SINGULARITY 01.pdf` deleted in working tree; `doc/SIHPresentation_SINGULARITY.pptx (1).pdf` (8 pages) is untracked current file.

## 12. Next Recommended Action
Execute **`IMP-01` → `IMP-02` → `IMP-03` → `IMP-06`** (fast, high-impact fixes requiring zero GPU training), push & run **`IMP-04` (`postgis.yml`)**, and request explicit user approval before **`IMP-05`** (extended RDD2022 training / `road_damage.pt` promotion).
