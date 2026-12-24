# Architecture Decision Records (Summary)

> **Purpose:** Active architectural decisions, rationale, and unresolved conflicts (`2026-12-24`).  
> **Historical ADRs (`ADR-001`–`ADR-009`):** [`../../project-tracker/ARCHITECTURE_DECISIONS.md`](../../project-tracker/ARCHITECTURE_DECISIONS.md)

| ID | Decision | Status | Details & Rationale |
|---|---|---|---|
| **ADR-001** | **Three-Tier Split (`edge/` ↔ `backend/` ↔ `frontend/`)** | ACCEPTED | Onboard inference minimizes bandwidth; centralized FastAPI coordinates persistence, RBAC, and WebSockets; Next.js serves authority portal. |
| **ADR-002** | **PostgreSQL + PostGIS (No MongoDB)** | ACCEPTED | Sole database technology (`0` MongoDB references in code). Runtime falls back explicitly to Haversine when PostGIS binaries are absent locally. |
| **ADR-003** | **Auth Boundary: JWT (Users) vs `X-API-Key` (Edge)** | ACCEPTED | Browser `Origin`/`Sec-Fetch-*` blocked from `X-API-Key`; WebSockets use first-frame JSON JWT auth (never query strings). |
| **ADR-004** | **Road Chunk Size: `500m` Default vs `~100m` Proposal** | **RECOMMENDED: `500m` official** | Master Context mentioned `~100m`; 8-page PPT states neither; code/DB/UI implement `500m` (`206` Pune chunks). `chunk_size_m` stays configurable for `100m`. Needs final team sign-off. |
| **ADR-005** | **Detector Architecture: `YOLOv8n` vs PPT `YOLOv11`** | **DISCREPANCY OPEN** | All code, weights (`models/yolov8n.pt`), and RDD2022 experiments use `YOLOv8n`. Update PPT Slide 3 to `YOLOv8n` (or benchmark/train `YOLOv11`). |
| **ADR-006** | **Road-Defect Training & Promotion Gate** | ACCEPTED | Full `RDD2022` India prep approved; **new expensive training and promotion to `models/road_damage.pt` require explicit separate approval** (`exp02` `0.0687` & `roi50` `0.3953` remain unpromoted). |
| **ADR-007** | **Edge Phase 2/3 Opt-In Preservation** | ACCEPTED | Keep `temporal_validator_mode="legacy_frames"`, `confidence_fusion_mode="legacy_frames"`, `nested_suppression_enabled=False`, thresholds `60/80` unchanged until labeled video-sequence GT exists. |
| **ADR-008** | **`RDD2022` Licensing Compliance (`CC BY-SA 4.0`)** | ACCEPTED | Because Figshare API returned `license: null` and upstream `sekilab/RoadDamageDetector` specifies `CC BY-SA 4.0`, adopt stricter `CC BY-SA 4.0` attribution/share-alike policy for redistributed derivatives. |
