# AI Agent Context Primer

> **Purpose:** Fast, high-signal context block for starting a new AI coding agent session cleanly.  
> **Companion Operating Rules:** [`../../AGENTS.md`](../../AGENTS.md) · [`../../frontend/AGENTS.md`](../../frontend/AGENTS.md)

## Quick Facts (`2026-12-24`)
- **Repo:** `/Users/arpit/Desktop/SIH/SIH` | **Branch:** `main` @ `986b053` (+ preserved uncommitted work)
- **Identity:** Team **SINGULARITY** · Platform **UrbanSense AI** · **`SIH26124`** (BEL, Software)
- **Stack:** Next.js `16.3.3` / React `19.2.8` / TS `5.9.3` / Leaflet `1.9.4` · FastAPI `0.168.3` / SQLAlchemy `2.1.10` / Alembic `1.20.1` (`a1b2c3d4e5f6`) · PostgreSQL `16.16` (no local PostGIS → Haversine) · PyTorch `2.16.0` (Apple M4 MPS) / Ultralytics `8.4.254` (`YOLOv8n`)
- **Active Weights:** `models/yolov8n.pt` (COCO, `46.2 FPS` warm MPS). **`models/road_damage.pt` is intentionally ABSENT** (RDD2022 30e `roi50` test `mAP@50 = 0.3953`, unpromoted).
- **Verified Suites:** BE `pytest` **`151/152`** (`1` PostGIS skip, exit `0`) · Edge `pytest` **`100/102`** (`2` missing V2/V3 `.pt`, exit `1`) · FE unit **`23/23`** (`exit 0`) · Playwright **`5/5`** (`exit 0`) · `next build` **`22/22`** (`exit 0`) · BE Ruff **`499` err** (`exit 1`) · FE ESLint **`10` err / `6` warn** (`exit 1`).
- **SIH26124 Score:** `6/22` SW verified (`27.3%`), `10` partial, `3` blocked, `3` not implemented (`11.75/22 = 53.4%` weighted SW; `0/22` strict HW + prod defect model).

## Non-Negotiable Constraints
1. Inspect `git status --short` before edits; never delete user files, datasets, checkpoints, or `project-tracker/reports/RDD2022_LICENSING_RECORD.md`.
2. Never run destructive Git commands, never commit/push without explicit approval, never print `.env` secrets.
3. Never start expensive ML training or promote `models/road_damage.pt` without explicit approval.
4. Keep Edge Phase 2/3 defaults (`legacy_frames`, `60/80`, `nested_suppression_enabled=False`) untouched unless instructed.
5. Never cite `benchmarks/reports/evaluation_report.json` (synthetic fixture).
6. For any scripted uvicorn run, pass `DEBUG=false` (`echo=settings.debug` stalls unread stdout pipes — `AUD-005`).

## Where To Look Next
- Open bugs: [`KNOWN_ISSUES.md`](./KNOWN_ISSUES.md)
- Next tasks: [`PENDING_TASKS.md`](./PENDING_TASKS.md)
- Full `2026-12-24` audit: [`../audits/2026-12-24/README.md`](../audits/2026-12-24/README.md)
- Docs index: [`../README.md`](../README.md)
