# Project Roadmap

> **Purpose:** Sequenced execution phases aligned with the `2026-12-24` audit.  
> **Detailed Task Matrix & Acceptance Criteria:** [`../handover/PENDING_TASKS.md`](../handover/PENDING_TASKS.md) · [`../audits/2026-12-24/13_PRIORITIZED_IMPLEMENTATION_ROADMAP.md`](../audits/2026-12-24/13_PRIORITIZED_IMPLEMENTATION_ROADMAP.md)

1. **Phase 1 — Hygiene, Security & CI Green (P0, Immediate)**
   - Fix `.dockerignore` (`~14.8 GB` exclusion), Backend Ruff (`499` err), Frontend ESLint (`10` err).
   - Authenticate `/data/evidence` and gate `GET /api/incidents`.
   - Commit and run `.github/workflows/postgis.yml` in GitHub Actions.
2. **Phase 2 — Core Road-Defect Model (P0, Approval Required)**
   - Decide & execute next `RDD2022` step (bottom-60% ROI / more epochs / multi-country data) to cross `mAP@50 >= 0.50` before promoting `models/road_damage.pt`.
3. **Phase 3 — Reliability, Calibration & PPT Alignment (P1)**
   - Replace `echo=settings.debug` with `SQL_ECHO` flag; seed `road_chunks` outside GET; clean missing-weight traceback.
   - Calibrate pedestrian-risk & rash-driving cooldowns; scope `edge` Compose env; align PPT (`YOLOv8n`, `Team ID`, Slide 4 Mitigation box).
   - Add plate bbox detector & PaddleOCR evaluation.
4. **Phase 4 — Remaining SIH Features & Hardening (P2–P3)**
   - Waterlogging, divider, zebra crossing, signboard, hit-and-run & school-zone geofencing.
   - `HttpOnly` JWT cookies (`BUG-008`), safer `torch.load` handling, GTFS route delays, trip-level OD, optional SMTP/FCM notifications.
