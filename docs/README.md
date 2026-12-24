# Documentation Portal — SINGULARITY (UrbanSense AI)

> **Purpose:** Central navigation index for every developer, reviewer, judge, and AI coding agent joining the repository.  
> **Last Updated:** `2026-12-24` (Baseline: `main` @ `986b053` + preserved working tree)

---

## Start Here

- **New to the project?** Read [`../README.md`](../README.md) → [`handover/HANDOVER_GUIDE.md`](./handover/HANDOVER_GUIDE.md) → [`handover/CURRENT_PROJECT_STATE.md`](./handover/CURRENT_PROJECT_STATE.md).
- **AI coding agent?** Read [`../AGENTS.md`](../AGENTS.md) → [`handover/AI_AGENT_CONTEXT.md`](./handover/AI_AGENT_CONTEXT.md) → [`../frontend/AGENTS.md`](../frontend/AGENTS.md) (for UI edits).
- **Evaluating SIH readiness?** Read [`audits/2026-12-24/README.md`](./audits/2026-12-24/README.md) → [`audits/2026-12-24/00_EXECUTIVE_SUMMARY.md`](./audits/2026-12-24/00_EXECUTIVE_SUMMARY.md).

---

## Documentation Directory

### Getting Started (`docs/getting-started/`)
- [`INSTALLATION.md`](./getting-started/INSTALLATION.md) — System prerequisites & installing `.venv`, Node, and PostgreSQL
- [`LOCAL_SETUP.md`](./getting-started/LOCAL_SETUP.md) — Step-by-step local startup (DB, Backend, Frontend, Edge)
- [`ENVIRONMENT_CONFIGURATION.md`](./getting-started/ENVIRONMENT_CONFIGURATION.md) — Complete `.env` variable reference & security rules
- [`TROUBLESHOOTING.md`](./getting-started/TROUBLESHOOTING.md) — Known setup issues (PostGIS, MPS, piped stdout stall, Docker, OCR)

### Architecture (`docs/architecture/`)
- [`SYSTEM_OVERVIEW.md`](./architecture/SYSTEM_OVERVIEW.md) — Five-layer overview & design principles
- [`SYSTEM_ARCHITECTURE.md`](./architecture/SYSTEM_ARCHITECTURE.md) — Verified component diagram & runtime responsibilities
- [`DATA_FLOW.md`](./architecture/DATA_FLOW.md) — Camera → Edge → Backend → DB → WS → GIS lifecycle
- [`DATABASE_ARCHITECTURE.md`](./architecture/DATABASE_ARCHITECTURE.md) — PostgreSQL `16.16`, 19 domain tables, Alembic chain, PostGIS vs Haversine
- [`AI_PIPELINE.md`](./architecture/AI_PIPELINE.md) — YOLO inference, ByteTrack/IoU, road mask, temporal validation, confidence fusion

### API Reference (`docs/api/`)
- [`API_DOCUMENTATION.md`](./api/API_DOCUMENTATION.md) — Verified REST route groups (`68` paths / `73` ops), WebSockets (`4`), auth matrix

### Development (`docs/development/`)
- [`DEVELOPMENT_GUIDE.md`](./development/DEVELOPMENT_GUIDE.md) — Workflow for backend, frontend, edge & migrations
- [`TESTING_GUIDE.md`](./development/TESTING_GUIDE.md) — Exact verified test commands, isolated test DB, Playwright E2E
- [`CODING_STANDARDS.md`](./development/CODING_STANDARDS.md) — Conventions, truthfulness rules, security patterns, lint status
- [`DEBUGGING_GUIDE.md`](./development/DEBUGGING_GUIDE.md) — Inspecting DB, logs, Edge provenance, `DEBUG=true` pipe hang

### Deployment (`docs/deployment/`)
- [`DEPLOYMENT_GUIDE.md`](./deployment/DEPLOYMENT_GUIDE.md) — Docker Compose, Render blueprint & pre-deploy blockers
- [`INFRASTRUCTURE.md`](./deployment/INFRASTRUCTURE.md) — GitHub Actions (`ci.yml`, `postgis.yml`), Dockerfiles, volumes & ports

### AI / ML (`docs/ai-ml/`)
- [`MODEL_INVENTORY.md`](./ai-ml/MODEL_INVENTORY.md) — All `.pt` weights on disk, unpromoted models & classifier V1–V4 status
- [`DATASET_DOCUMENTATION.md`](./ai-ml/DATASET_DOCUMENTATION.md) — `RDD2022` India, `RAD`, licensing (`CC BY-SA 4.0` policy) & splits
- [`EXPERIMENTS.md`](./ai-ml/EXPERIMENTS.md) — Verified experiment metrics (`exp01`, `exp02`, `RDD2022` 30e A/B, Phase 2/3 fusion)

### Project & SIH (`docs/project/`)
- [`PROJECT_OVERVIEW.md`](./project/PROJECT_OVERVIEW.md) — Identity, problem statement `SIH26124`, objectives & scope
- [`SIH_REQUIREMENTS.md`](./project/SIH_REQUIREMENTS.md) — Official requirement summary & compliance scores
- [`FEATURE_STATUS.md`](./project/FEATURE_STATUS.md) — High-level status across verified, partial, blocked & missing features
- [`ROADMAP.md`](./project/ROADMAP.md) — Prioritized `P0–P3` roadmap
- [`MASTER_PROJECT_TRACKER.md`](./project/MASTER_PROJECT_TRACKER.md) — Consolidated master tracker snapshot (`2026-12-24`)

### Handover (`docs/handover/`)
- [`HANDOVER_GUIDE.md`](./handover/HANDOVER_GUIDE.md) — 10-step onboarding guide for incoming developers
- [`CURRENT_PROJECT_STATE.md`](./handover/CURRENT_PROJECT_STATE.md) — Live verified state of every layer (`2026-12-24`)
- [`KNOWN_ISSUES.md`](./handover/KNOWN_ISSUES.md) — Ranked active bugs, security findings & technical debt
- [`PENDING_TASKS.md`](./handover/PENDING_TASKS.md) — Prioritized remaining work table (`IMP-01`–`IMP-22`)
- [`AI_AGENT_CONTEXT.md`](./handover/AI_AGENT_CONTEXT.md) — Compact high-signal primer for new AI agent sessions

### Architecture Decisions (`docs/decisions/`)
- [`ARCHITECTURE_DECISIONS.md`](./decisions/ARCHITECTURE_DECISIONS.md) — Key ADRs (`500m` vs `100m`, `YOLOv8n`, PostGIS fallback, training gate)

### Audits (`docs/audits/`)
- [`2026-12-24/README.md`](./audits/2026-12-24/README.md) — Complete 16-report audit + `compliance_matrix.json`

---

## Preserved Legacy & Reference Locations (Outside `docs/`)

| Path | Why Preserved Here | Contents |
|---|---|---|
| [`../doc/`](../doc/) | Git-tracked historical docs + user-owned presentation PDF | Official `SIH26124` problem statement `.txt`, `SIHPresentation_SINGULARITY.pptx (1).pdf` (8 pp.), Master Context `.txt`, older audits (`ARCHITECTURE.md`, `CURRENT_STATE.md`, `FINAL_IMPLEMENTATION_PLAN.md`, `API_FRONTEND_CONTRACT_AUDIT.md`, `SIH_COMPLETE_TECHNICAL_AUDIT_REPORT.md`, `SINGULARITY_SIH_COMPLETE_GAP_ANALYSIS.md`) |
| [`../project-tracker/`](../project-tracker/) | Referenced by `scripts/prepare_rdd2022_india.py:827` | Full chronological `CHANGELOG.md`, `TASK_*.md` historical sprint reports, `RDD2022_*.md` & `EDGE_*.md` technical reports |
| [`../models/classification/`](../models/classification/) | Co-located with offline MobileNetV3 research code | V1–V4 dataset, training, error analysis & deployment decision reports |
| [`../frontend/AGENTS.md`](../frontend/AGENTS.md) | Managed automatically by `next dev` | Next.js 16 breaking-change agent instructions |

> **Rule:** Treat `doc/CURRENT_STATE.md` (`2026-08-27`) and `project-tracker/TECHNOLOGY_STACK_INVENTORY.md` as **historical snapshots**. Use `docs/` for current verified truth.
