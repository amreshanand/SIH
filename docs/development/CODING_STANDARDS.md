# Coding Standards

> **Purpose:** Repository conventions for Python, TypeScript/React, security, and truthful reporting.

## Python (Backend & Edge)
- Target **Python `3.12+`** with explicit type annotations (`X | None`, `list[...]`, `dict[...]`).
- Validate all API inputs/outputs with Pydantic v2 models (`Field` bounds, enums/patterns).
- Follow `ruff` rules (note: `backend/` currently carries `499` legacy Ruff findings tracked in `AUD-002`; new/edited code must stay clean on `F401,F821,F841,E712,I001,W291,W293,F541`).
- Never swallow exceptions silently in production paths; log with context and **never log secret values**.
- Never construct SQL with unvalidated f-strings; allowlist dynamic table names (as in `spatial.py`).

## TypeScript / Next.js (`frontend/`)
- Strict TypeScript (`strict: true`, `npx tsc --noEmit` must exit `0`).
- Obey `frontend/AGENTS.md` (Next.js 16 conventions).
- Never render untrusted strings via `innerHTML` or inline `onclick`; use `mapPopups.ts` + `sanitize.ts`.
- Avoid `Math.random()` inside render or synthetic telemetry submissions in production screens (see `AUD-011`).

## Truthfulness & AI/ML Hygiene
- Never fabricate metrics, vehicle counts, detection confidence, or GPS coordinates.
- Always surface explicit provenance (`InferenceMode`, `ai_mode`, `gps_source`, `fusion_mode`).
- Never commit `.pt` weights, raw datasets, or `.env`.
- Never cite `benchmarks/reports/evaluation_report.json` (synthetic test fixture).
