# EXECUTION REPORT — TASK-P1-02: AUTHENTICATED BINARY EVIDENCE UPLOAD & URL ALIGNMENT

## 1. Task Summary and Final Status
- **Task ID & Title:** `TASK-P1-02` — Authenticated Binary Evidence Upload & URL Alignment
- **Tracker Items Covered:** `FE-BACK-012`, `FE-EDGE-015`, `FE-EDGE-017`, `FE-FRONT-007`, `BUG-015`, `API-EVD-01`, `API-SYS-03`
- **Date:** `2026-12-21`
- **Final Status:** **DONE — TESTED (Backend + Edge + Frontend Unit/Build + Real PostgreSQL 16 E2E Verified; Playwright Live Browser Render Pending)**

---

## 2. Phase A — Investigation & Root-Cause Summary
1. **Missing Multipart Upload Endpoint & Path Alignment (`FE-BACK-012` / `BUG-015`):**
   - `backend/app/api/router.py` had no `/api/evidence` upload route, while `backend/app/__init__.py` mounted static `/data/evidence` via a separate relative path calculation instead of `settings.resolve_path(settings.evidence_dir)`.
2. **Edge BBox Resize Bug & Local Path Leakage (`FE-EDGE-015` / `BUG-015`):**
   - `edge/evidence/capture.py` downscaled frames wider than `self.max_width` (`1920 -> 640`) without scaling `bbox` coordinates, drawing annotations off-target on resized evidence images.
   - `edge/main.py` assigned the local Edge filesystem path to `event.evidence_url` and posted only event JSON to `/api/events`, leaving remote dashboards unable to fetch images (`404`).
3. **Offline Upload Queue Data Loss & Crash State Issues (`FE-EDGE-017` / `BUG-015`):**
   - `edge/events/upload_queue.py` dropped retry-exhausted records from `_pending` inside `mark_failed()` without recording them in `_dead_letters`, allowed `_states` to grow without bound, and did not reset stale `UPLOADING` states upon `_load_from_disk()`.
4. **Frontend Evidence URL Resolution Mismatch (`FE-FRONT-007` / `BUG-015`):**
   - `frontend/lib/api.ts` passed `/evidence/...` paths directly to `${API_BASE}/evidence/...` instead of aligning to backend's `/data/evidence/...` mount, risked duplicate `/api` or prefix concatenation, and accepted `data:` schemes without traversal/backslash filtering.

---

## 3. Exact Files Created and Modified

| File | Exact Modification |
|---|---|
| `backend/app/core/config.py` | Added `evidence_max_upload_bytes: int = 10 * 1024 * 1024`. |
| `backend/app/__init__.py` | Aligned static `/data/evidence` mount directory to `str(settings.resolve_path(settings.evidence_dir))`. |
| `backend/app/api/evidence.py` *(new)* | Implemented `POST /api/evidence` with `require_edge_device`, traversal/extension/MIME checks, bounded upload read, JPEG/WebP magic bytes + Pillow container `verify()`, MIME/extension cross-check, atomic write (`NamedTemporaryFile` + `fsync` + `0o644` + `os.replace`) with unique server filename `ev_{ts}_{uuid12}.{ext}`, and clean metadata JSON response. |
| `backend/app/api/router.py` | Registered `evidence.router` under `/api`. |
| `edge/evidence/capture.py` | Scaled and clamped `(bx1, by1, bx2, by2)` using `scale = self.max_width / w` when resizing frames. |
| `edge/events/upload_queue.py` | Added `prepare_event_payload()` (stripping `_`-prefixed internal metadata), `update_event()`, `dead_letters` property, `_move_to_dead_letters()` on retry exhaustion (`_retry_attempts`, `_failed_at`, `_failure_reason`) and `dead_letter()`, `_prune_states()` (`max_state_history=2000`, protecting active/dead-letter/retry items), deduplicated `requeue_dead_letters()`, and crash recovery of interrupted `UPLOADING` entries on `_load_from_disk()`. |
| `edge/main.py` | Updated `_queue_event()` to keep `evidence_url=None` and store `_local_evidence_path`; added `_upload_evidence_file()`, `_submit_queued_event()`, and shared `_flush_upload_batch()` used by both `_upload_loop()` and `_close_session()` so binary evidence uploads to `POST /api/evidence` before `POST /api/events` and upload failures preserve queue/dead-letter state without submitting events with fake or local URLs. |
| `frontend/lib/api.ts` | Updated `getEvidenceImageUrl(url, apiBase = API_BASE)` with `normalizeApiOrigin()`, `/data/evidence/` & legacy `/evidence/` alignment, bare filename normalization, and scheme/traversal sanitization (`javascript:`, `data:`, `vbscript:`, `file:`, `..`, `\`, control chars). |
| `backend/tests/test_evidence_upload.py` *(new)* | Added 7 backend & E2E integration tests covering JPEG/WebP uploads, unique filenames, Edge auth isolation (`401`/`403`), corrupt/spoofed/oversized/empty/traversal rejections (`400`/`413`/`415`), HTTP 200 byte-for-byte static retrieval, and real Edge -> FastAPI -> PostgreSQL -> Issue `evidence_urls` integration. |
| `edge/tests/test_evidence_upload_p1_02.py` *(new)* | Added 8 unit/mock tests covering `EvidenceCapture` resize bbox scaling, `prepare_event_payload`, dead-letter persistence/requeue, `UPLOADING` recovery + bounded `_states`, `update_event`, binary-first upload sequence, and HTTP/network failure retention. |
| `frontend/tests/evidenceUrl.test.ts` *(new)* | Added 3 Node unit test blocks verifying `/data/evidence`, `/api` origin stripping, legacy `/evidence/` normalization, bare filenames, valid `http`/`https`, and unsafe scheme/traversal rejection. |

---

## 4. Verification Commands and Observed Results (Post-Final-Edit)

| Check | Exact Command | Outcome | Observed Counts / Notes |
|---|---|---|---|
| **Ruff (New P1-02 Python Files)** | `.venv/bin/ruff check backend/app/api/evidence.py backend/tests/test_evidence_upload.py edge/tests/test_evidence_upload_p1_02.py` | **PASSED** (`exit 0`) | `All checks passed!` (`0` errors) |
| **Backend Full Suite (Postgres 16)** | `.venv/bin/pytest backend/tests/ -v` | **PASSED** (`exit 0`) | **`120 passed, 1 warning`** in `37.15s` (incl. `test_evidence_upload.py` `7/7`, `test_auth_security.py` `17/17`, `test_event_ingestion.py` `7/7`) |
| **Edge Non-ML Suite** | `.venv/bin/pytest edge/tests/test_evidence_upload_p1_02.py edge/tests/test_events.py edge/tests/test_edge_hardening.py edge/tests/test_temporal_tracking_p0_05.py -v` | **PASSED** (`exit 0`) | **`43 passed`** in `0.33s` (incl. `test_evidence_upload_p1_02.py` `8/8`) |
| **Frontend Typecheck + Unit/DOM Tests** | `cd frontend && npx tsc --noEmit && npx tsc --module commonjs --moduleResolution node --target ES2022 --esModuleInterop --skipLibCheck --strict --outDir .test-build tests/liveFeed.test.ts tests/mapSecurity.test.ts tests/evidenceUrl.test.ts && node --test .test-build/tests/*.test.js && rm -rf .test-build` | **PASSED** (`exit 0`) | **`0` TS errors**; **`12/12` `node --test` passed** (`evidenceUrl.test.ts` `3/3`, `liveFeed.test.ts` `5/5`, `mapSecurity.test.ts` `4/4`) |
| **Frontend Targeted Lint + Production Build** | `cd frontend && npx eslint lib/api.ts tests/evidenceUrl.test.ts && npm run build` | **PASSED** (`exit 0`) | **`0` ESLint problems on P1-02 files**; Next.js `16.3.3` built **`22/22` routes** |
| **Repo Python AST Check** | `ast.parse()` across all non-venv `.py` files | **PASSED** (`exit 0`) | **`203/203` valid** |
| **ML Edge / Playwright / Docker** | `edge/tests/test_classification_v2..4.py`, Playwright UI, Docker build | **BLOCKED / NOT RUN** | Pre-existing environment limits (`torch`/weights absent, no Playwright suite, no Docker CLI) |

---

## 5. Tracker & Progress Impact
- **`FE-BACK-012`:** `PARTIALLY IMPLEMENTED` (`40%`) -> **`DONE — TESTED`** (`90%`)
- **`FE-EDGE-015`:** `PARTIALLY IMPLEMENTED` (`40%`) -> **`DONE — TESTED`** (`90%`)
- **`FE-EDGE-017`:** `PARTIALLY IMPLEMENTED` (`40%`) -> **`DONE — TESTED`** (`90%`)
- **`FE-FRONT-007`:** `FAILED` (`20%`) -> **`DONE — TESTED`** (`90%`)
- **`BUG-015`:** `OPEN` -> **`FIXED & VERIFIED (BACKEND / EDGE / UNIT; PLAYWRIGHT UI PENDING)`**
- **Weighted Engineering Completion:** `50.20 / 113 (44.4%)` -> **`52.40 / 113 (46.4%)`**
- **Verified Official SIH26124 Completion:** Remains **`0 / 22 (0.0%)`** (OR-15 still awaits GPS `fixed` flag / dup `event_id` idempotency in `TASK-P1-03` and model weights in `TASK-P1-01`).

---

## 6. Acceptance Checklist

| Criterion | Status | Evidence |
|---|---|---|
| `POST /api/evidence` requires `require_edge_device` (no anonymous/JWT/browser bypass) | **PASS** | `test_evidence_upload_auth_enforcement` (`401`/`403`) |
| Rejects unsupported MIME/ext, spoofed/corrupt bytes, empty, oversized, path traversal | **PASS** | `test_evidence_upload_rejects_*` (`400`/`413`/`415`) |
| Atomic unique storage & `/data/evidence/...` HTTP 200 static serve match | **PASS** | `test_evidence_upload_jpeg_and_static_serve`, `test_evidence_upload_webp_and_static_serve`, `test_evidence_upload_unique_filenames_no_overwrite` |
| `EvidenceCapture` scales `bbox` proportionally on resize | **PASS** | `test_evidence_capture_scales_bbox_on_resize` |
| `EventUploadQueue` retains dead letters, recovers `UPLOADING`, bounds `_states`, strips `_` keys | **PASS** | `test_upload_queue_*` & `test_prepare_event_payload_strips_private_keys` |
| `EdgePipeline` uploads binary first, attaches remote `evidence_url`, prevents fake/local URL submission on error | **PASS** | `test_edge_pipeline_*` + `test_end_to_end_edge_capture_upload_ingest_and_static_serve` |
| `getEvidenceImageUrl()` resolves `/data/evidence/...`, `/evidence/...`, and rejects unsafe schemes/traversal | **PASS** | `tests/evidenceUrl.test.ts` (`3/3`) + `npm run build` |
| Live Chromium browser visual load check (`QA-FE-05`) | **NOT VERIFIED** | Playwright E2E suite not configured |

---

## 7. Next Recommended Task
Proceed with **`TASK-P1-03` (Duplicate Event Idempotency, GPS `fixed` Flag, Collision-Free `_next_event_id`, & Atomic `POST /api/events`)** (or **`TASK-P1-01`** once PyTorch/YOLO weights are provisioned).
