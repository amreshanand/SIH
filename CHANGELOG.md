# CHANGELOG — SINGULARITY (UrbanSense AI)

> High-level release and documentation changelog.  
> For the full granular engineering & sprint history (`480+` lines), see [`project-tracker/CHANGELOG.md`](./project-tracker/CHANGELOG.md).

## [Unreleased] — `2026-12-24` (Working Tree, Not Committed)

### Documentation & Repository Organization
- Reorganized repository documentation under structured [`docs/`](./docs/README.md) hierarchy (`getting-started/`, `architecture/`, `api/`, `development/`, `deployment/`, `ai-ml/`, `project/`, `audits/2026-12-24/`, `handover/`, `decisions/`).
- Moved the `2026-12-24` comprehensive audit suite (`16` reports + `compliance_matrix.json`) from `reports/comprehensive_audit/` → [`docs/audits/2026-12-24/`](./docs/audits/2026-12-24/README.md) with index.
- Moved root `SINGULARITY_MASTER_PROJECT_TRACKER.md` → [`docs/project/MASTER_PROJECT_TRACKER.md`](./docs/project/MASTER_PROJECT_TRACKER.md) and `SINGULARITY_CURRENT_STATE.md` → [`docs/handover/CURRENT_PROJECT_STATE.md`](./docs/handover/CURRENT_PROJECT_STATE.md).
- Added root [`AGENTS.md`](./AGENTS.md), [`CONTRIBUTING.md`](./CONTRIBUTING.md), updated root [`README.md`](./README.md), and created full developer handover guides without altering any application logic, DB schemas, or model weights.
- Preserved `doc/` (official PS, 8-page PPT PDF, legacy docs) and `project-tracker/` (referenced by `scripts/prepare_rdd2022_india.py:827`) intact.

### Technical Audit Findings (`2026-12-24`)
- Verified live: `151/152` backend pytest (`1` PostGIS skip), `100/102` edge pytest (`2` missing V2/V3 `.pt`), `23/23` FE unit tests, `5/5` Playwright Chromium E2E, `22/22` Next.js build routes, `18/18` live `:3000` routes HTTP `200`, `46.2 FPS` warm MPS `yolov8n.pt`.
- Logged critical open items: `AUD-001` (`.dockerignore` missing ~14.8 GB dataset exclusions), `AUD-002` (backend Ruff `499` err), `AUD-003` (frontend ESLint `10` err), `AUD-004` (unauthenticated `/data/evidence` mount), `AUD-005` (`echo=settings.debug` 136 KB bulk-insert log stall), `BUG-001` (`road_damage.pt` unpromoted), `BUG-009` (no local PostGIS).

### Previous Working-Tree Changes (Pre-Existing, Preserved)
- **RDD2022 India 30-epoch A/B evaluation (`2026-12-24`):** Completed Exp A (`full`, test `mAP@50=0.3830`) and Exp B (`roi50`, test `mAP@50=0.3953`, `197.4 FPS`); neither promoted to `models/road_damage.pt`.
- **Edge Phase 2/3 (`2026-12-24`):** Added opt-in `ContainmentSuppressor`, `time_aware` `TemporalValidator`, and `time_aware` `ConfidenceFusionEngine` (`legacy_frames` defaults unchanged); fixed `NaN -> 1.0` clamp bug.
- **Traffic & CI (`2026-12-23`):** Removed silent `DEFAULT_DISTRIBUTION` fabrication in `backend/app/services/traffic_service.py`; added `.github/workflows/postgis.yml` (unrun); fixed `ci.yml` & `docker-compose.yml` sync URL scheme.

## [Baseline] — `986b053` (`origin/main`)
- See [`project-tracker/CHANGELOG.md`](./project-tracker/CHANGELOG.md) for all prior entries (`CHG-2026-12-23-06` and earlier).
