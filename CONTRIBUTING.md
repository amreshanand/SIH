# Contributing to SINGULARITY (UrbanSense AI)

> **Purpose:** Guidelines for contributors making safe, verifiable changes without breaking existing architecture, datasets, or SIH truthfulness standards.

## 1. Before You Start
1. Read [`README.md`](./README.md), [`AGENTS.md`](./AGENTS.md), and [`docs/handover/CURRENT_PROJECT_STATE.md`](./docs/handover/CURRENT_PROJECT_STATE.md).
2. Check current branch and uncommitted files:
   ```bash
   git status --short
   git diff --stat
   ```
3. Never overwrite uncommitted files owned by teammates or local user artifacts (e.g., presentation PDFs, datasets, `.env`).

## 2. Branch & Commit Conventions
- Work on feature/fix branches branched from `main` (e.g., `fix/dockerignore-datasets`, `feat/evidence-auth`).
- Use Conventional Commits: `feat(scope): ...`, `fix(scope): ...`, `docs(scope): ...`, `test(scope): ...`, `chore(scope): ...`.
- **Never** commit `.env`, API keys, JWT secrets, raw datasets (`data/rdd2022_*`, `data/rad_dataset/`), model weights (`*.pt`), or large evidence JPEGs.
- **Never** run `git reset --hard`, `git clean -fd`, or force-push on shared branches.

## 3. Coding & Architecture Standards
- Preserve existing 3-tier separation (`edge/` ↔ `backend/` ↔ `frontend/`).
- Follow [`docs/development/CODING_STANDARDS.md`](./docs/development/CODING_STANDARDS.md) (Python type hints, Pydantic v2 schemas, DOM-safe Leaflet popups via `mapPopups.ts` + `sanitize.ts`, `frontend/AGENTS.md` Next.js 16 rules).
- Keep `edge/` authentication strictly on `X-API-Key` (non-browser) and dashboard users on Bearer JWT.
- **No fake fallbacks or silent mocks:** Missing weights must report `DEGRADED`/`OFFLINE`; missing traffic telemetry must return `None` rather than fabricated counts.
- **ML Approval Gate:** Do not start expensive GPU training or promote weights to `models/road_damage.pt` without documented evaluation + team sign-off.

## 4. Verification Before Opening a PR
Run the relevant checks from [`docs/development/TESTING_GUIDE.md`](./docs/development/TESTING_GUIDE.md):
- Backend: `pytest` against isolated `urbansense_test` + `ruff check app tests`
- Edge: `.venv/bin/pytest edge/tests/ -q -rs` + Edge core Ruff
- Frontend: `npx tsc --noEmit`, unit tests, `npm run lint`, `npm run build`, and `npm run test:e2e` for UI/map/auth changes
- Docs: verify no broken relative Markdown links (`docs/README.md`)

## 5. Updating Documentation
Whenever you change APIs, migrations, env vars, models, or task status:
1. Update the matching doc under `docs/`.
2. Update [`docs/handover/CURRENT_PROJECT_STATE.md`](./docs/handover/CURRENT_PROJECT_STATE.md) and [`docs/handover/PENDING_TASKS.md`](./docs/handover/PENDING_TASKS.md).
3. Add a dated entry to [`CHANGELOG.md`](./CHANGELOG.md) (and `project-tracker/CHANGELOG.md` for detailed sprint tracking).
