# CURRENT_PROJECT_STATE — SINGULARITY (UrbanSense AI)

> Snapshot generated **`2026-12-24`** from direct code inspection, DB queries, and live command execution at commit `986b053` (+ 30 modified, 28 untracked pre-existing files preserved untouched).
> Authoritative task tracker: [`../project/MASTER_PROJECT_TRACKER.md`](../project/MASTER_PROJECT_TRACKER.md) | Full audit suite: [`../audits/2026-12-24/README.md`](../audits/2026-12-24/README.md)

## Quick Status Table

| Layer | Working Right Now? | Evidence | Key Blocker / Gap |
|---|---|---|---|
| **PostgreSQL `16.16`** | **YES** (non-PostGIS) | Live on `127.0.0.1:5432`, 20 tables @ `a1b2c3d4e5f6` | Local PostGIS binaries absent (`Haversine` fallback active) |
| **FastAPI Backend** | **YES** | `151/152` pytest (`exit 0`), live GETs `3.4–68.1 ms`, `10/10` unauth guards `401` | Ruff CI fails (`499` err); `/data/evidence` unauth; `echo=settings.debug` stall |
| **Next.js 16 Frontend** | **YES** | Live `:3000` (`18/18` HTTP `200`), `next build 22/22`, `23/23` unit, `5/5` Playwright | ESLint CI fails (`10` err); `fleet` random ping button; `localStorage` JWT |
| **Edge AI (Vehicles/People)** | **YES** (`DEGRADED`) | `models/yolov8n.pt` live on Apple M4 MPS (`46.2 FPS` warm, `94` dets/10f) | IoU tracker fallback; OCR off; noisy rash/ped cooldown |
| **Edge AI (Road Defects)** | **NO (Unpromoted)** | RDD2022 Exp B `roi50` test `mAP@50=0.3953` (`D40=0.3727`, `197.4 FPS`) | `models/road_damage.pt` intentionally absent; awaiting training/promotion approval |
| **Docker / Cloud** | **NO (Unverified)** | YAML `6/6` valid | Docker absent locally; `.dockerignore` leaks `14.8 GB` datasets; Render free lacks PostGIS & persistent disk |

## Exact Latest Verification Totals (`2026-12-24`)
- **Backend `pytest`:** `151 passed, 1 skipped` (`exit 0`)
- **Edge `pytest`:** `100 passed, 2 failed` (`exit 1` — missing V2/V3 `.pt`)
- **Frontend unit (CI cmd):** `23 passed, 0 failed` (`exit 0`)
- **Frontend Playwright E2E:** `5 passed, 0 failed` (`exit 0`, `22.0s`)
- **Frontend `tsc` / `next build`:** `0` errors / `22/22` routes (`exit 0`)
- **Frontend `eslint`:** `10 errors, 6 warnings` (`exit 1`)
- **Backend Ruff (CI cmd):** `499 errors` (`exit 1`)
- **Edge Ruff (CI core rules):** `0 errors` (`exit 0`)

## SIH26124 Compliance Snapshot
- **Verified (SW / pretrained COCO):** `6 / 22` (`27.3%`)
- **Partially Implemented:** `10 / 22` (`45.5%`)
- **Blocked:** `3 / 22` (`13.6%` — potholes, damaged roads, PostGIS runtime)
- **Not Implemented:** `3 / 22` (`13.6%` — missing dividers, zebra crossings, hit-and-run)
- **Weighted Software Score:** `11.75 / 22` (`53.4%`)
- **Strict Full Compliance (real HW + prod defect model):** `0 / 22` (`0.0%`)

## Top 5 Things to Fix Next
1. `.dockerignore`: exclude `data/rdd2022_*/`, `data/rad_dataset/`, `data/evidence/*.jpg` (stops `14.8 GB` Docker copy bloat).
2. Fix CI lint failures (`ruff` 499 errors + `eslint` 10 errors).
3. Protect `/data/evidence` behind auth and gate `GET /api/incidents`.
4. Commit & execute `.github/workflows/postgis.yml` in GitHub Actions.
5. Decide & approve next RDD2022 step (`roi50` / bottom-60% ROI / more epochs / multi-country) before promoting `models/road_damage.pt`.
