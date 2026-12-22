# UrbanSense AI — API & Frontend Contract Audit (V2 Image Classification Integration)

> **Scope:** Synchronization of auxiliary 4-class road-issue classification (`v2.0.0`, `4_class_clean_v2`) across Edge, FastAPI Backend, PostgreSQL/Alembic, WebSockets, and Next.js Frontend without altering the 9-class YOLOv8 detection taxonomy.

---

## 1. Boundary & Coexistence Guarantees

| Layer | Primary Object Detection (Unchanged) | Auxiliary Image Classification (New V2) |
| :--- | :--- | :--- |
| **Taxonomy** | 9-class YOLOv8 pavement defects (`pothole`, `longitudinal_crack`, `transverse_crack`, `alligator_crack`, `edge_break`, `rutting`, `manhole`, `patch_failure`, `surface_wear`) | 4-class clean image classifier (`Broken Road Sign Issues`, `Damaged Road Issues`, `Illegal Parking Issues`, `Pothole Issues`) + `OUT_OF_SCOPE` |
| **DB Storage** | `events.event_type`, `issues.issue_type`, `metadata_json` (`bbox`, `track_id`, `source_model`) | Nullable `JSONB` columns `events.classification_json` and `issues.classification_json` |
| **Mapping Rule** | Authoritative ticket/department routing | Explicit `CLASSIFIER_TO_YOLO_COMPATIBILITY` advisory list; signage/parking map to `[]` (no silent coercion) |
| **Human Loop** | Multi-bus transit verification (`/api/verification`) | Operator classification review (`POST /api/issues/{id}/classification-review`) |

---

## 2. Database & Alembic Migration Safety

- **Migration:** [8a9b0c1d2e3f_add_classification_metadata.py](file:///Users/amresh/Desktop/SIH/backend/alembic/versions/8a9b0c1d2e3f_add_classification_metadata.py) (revises `7a8b9c0d1e2f`).
- **Safety:** Adds nullable `JSONB` `classification_json` columns to `events` and `issues`. Zero destructive column drops, zero table locks on backfills, reversible via `alembic downgrade -1`. Legacy rows without `classification_json` fall back cleanly to `metadata_json.get("classification")` or `None`.
- **Verification:** Executed `alembic upgrade head -> downgrade -1 -> upgrade head` against PostgreSQL `urbansense_test` cleanly.

---

## 3. Backend Schema & Endpoint Matrix

| Endpoint / Schema | Method | Contract Details | Implementation |
| :--- | :---: | :--- | :--- |
| `EventCreate` / `EventResponse` | `POST /api/events`, `GET /api/events` | Optional `classification: ClassificationEvidence \| null`; persists `classification_json` and mirrors into `Issue.classification_json` on first create/merge without overwriting prior human-reviewed (`CONFIRMED`/`OVERRIDDEN`/`REJECTED`) state. | [schemas/classification.py](file:///Users/amresh/Desktop/SIH/backend/app/schemas/classification.py), [schemas/event.py](file:///Users/amresh/Desktop/SIH/backend/app/schemas/event.py), [api/events.py](file:///Users/amresh/Desktop/SIH/backend/app/api/events.py), [services/issue_service.py](file:///Users/amresh/Desktop/SIH/backend/app/services/issue_service.py) |
| `IssueResponse` | `GET /api/issues`, `GET /api/issues/{id}` | Exposes `classification: ClassificationEvidence \| null` independently of `issue_type`. | [schemas/issue.py](file:///Users/amresh/Desktop/SIH/backend/app/schemas/issue.py), [models/issue.py](file:///Users/amresh/Desktop/SIH/backend/app/models/issue.py) |
| Human Review | `POST /api/issues/{issue_id}/classification-review` | Protected by `require_authority` (`401` unauth, `403` viewer). Accepts `ClassificationReviewRequest` (`human_review_status`, `reviewed_label`, `notes`), writes `AuditLog` (`CLASSIFICATION_REVIEWED`) and `IssueResolution`, broadcasts WS `issue_updated`. | [api/issues.py](file:///Users/amresh/Desktop/SIH/backend/app/api/issues.py) |
| Analytics Summary | `GET /api/analytics/classification-summary` | Returns `{ model_version, taxonomy, total_classified_issues, out_of_scope_count, by_predicted_class, by_human_review_status }`, separate from YOLO `defect-trends`. | [api/analytics.py](file:///Users/amresh/Desktop/SIH/backend/app/api/analytics.py) |
| System Models & Health | `GET /api/system/models`, `GET /api/system/health` | Adds `issue_classifier_v2` status (`model_version`, `taxonomy`, `classes`, `available`, `size_bytes`) and `"image_classification"` capability badge. | [api/health.py](file:///Users/amresh/Desktop/SIH/backend/app/api/health.py), [services/capabilities.py](file:///Users/amresh/Desktop/SIH/backend/app/services/capabilities.py) |

---

## 4. WebSocket Payloads

- `new_event` (`events` channel, emitted in [api/events.py](file:///Users/amresh/Desktop/SIH/backend/app/api/events.py)): Preserves all existing keys and appends `"classification": ClassificationEvidence | None` when present.
- `issue_updated` (`events` channel, emitted in [api/issues.py](file:///Users/amresh/Desktop/SIH/backend/app/api/issues.py)): Emits `{ type: "issue_updated", issue_id, status, classification }` after operator review.

---

## 5. Frontend TypeScript & UI Synchronization

- **Types:** [frontend/types/index.ts](file:///Users/amresh/Desktop/SIH/frontend/types/index.ts) adds `HumanReviewStatus`, `ClassificationPrediction`, `ClassificationEvidence`, `ClassificationSummary`, and `classification?: ClassificationEvidence | null` on `Event` and `Issue`.
- **API Client:** [frontend/lib/api.ts](file:///Users/amresh/Desktop/SIH/frontend/lib/api.ts) adds `reviewIssueClassification(id, data)`, `getClassificationSummary()`, and aligned `issue_classifier_v2` field types (`model_version`, `taxonomy`, `classes`) on `getSystemModels()`.
- **Issue Detail (`/issues/[id]`):** [frontend/app/issues/[id]/page.tsx](file:///Users/amresh/Desktop/SIH/frontend/app/issues/%5Bid%5D/page.tsx) adds the **Auxiliary Image Classification Evidence** panel distinguishing YOLO detection badge, 4-class V2 label, Out-of-Scope warning badge (`raw_top_class`, `out_of_scope_reason`), calibrated confidence & margin, YOLO compatibility classes, 4-class probability bars, and operator `Confirm Class` / `Override` / `Reject` actions.
- **Verification (`/verification`):** [frontend/app/verification/page.tsx](file:///Users/amresh/Desktop/SIH/frontend/app/verification/page.tsx) displays compact classifier V2 + OOS + human-review badges with a direct `Review →` link alongside transit verification cards.
- **Analytics (`/analytics`):** [frontend/app/analytics/page.tsx](file:///Users/amresh/Desktop/SIH/frontend/app/analytics/page.tsx) adds a dedicated **Auxiliary Image Classification Summary** card explicitly marked `Separate from 9-Class YOLO`.
