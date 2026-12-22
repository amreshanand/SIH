# EXECUTION REPORT — TASK-P0-05

## A. Task Summary
- **Task ID & Title:** `TASK-P0-05` — Fix Edge Temporal Validation, `EventEngine` Double-Gating & ByteTrack ID Persistence
- **Start & Completion Date:** `2026-12-21`
- **Final Status:** **COMPLETED (UNIT / PIPELINE-MOCK VERIFIED; REAL YOLO WEIGHTS, LIVE CAMERA HW & `byte_tracker` PACKAGE PENDING)**
- **Short Explanation:** Eliminated sequential double-gating between `TemporalValidator` and `EventEngine` (`BUG-002`) by introducing explicit `temporally_confirmed=True` handoff and per-track cooldown keys `(class_name, track_id)`, while preserving original `min_observations` behavior for direct unconfirmed callers. Fixed `ByteTrackEngine` identity instability (`BUG-010`) by persisting `self._bt_id_map: dict[tuple[int, str], int]`, enforcing class compatibility in both IoU fallback and ByteTrack mapping, purging expired mappings on `_prune_lost()`, and adding `reset()`.

---

## B. Initial Investigation

### Files Inspected
- `edge/events/engine.py` (full read, lines 1–217)
- `edge/tracking/bytetrack_engine.py` (full read, lines 1–360)
- `edge/validation/temporal_validator.py` (full read, lines 1–183)
- `edge/main.py` (`EdgePipeline.__init__`, `_event_engine_for`, `_process_frame`, `_queue_event` caller flow)
- `edge/inference/result.py`, `edge/config/settings.py`, `edge/segmentation/road_segmenter.py`, `edge/validation/area_validator.py`, `edge/validation/confidence_fusion.py`, `edge/tracking/vehicle_tracker.py`
- `edge/tests/test_events.py`, `edge/tests/test_edge_hardening.py`, `scripts/test_full_flow.py`

### Call Flow Traced
`EdgePipeline._process_frame()` → `ByteTrackEngine.process(all_detections, frame)` → `RoadSegmenter` & `AreaValidator` filtering → `TemporalValidator.update_frame(valid_defects, defect_overlap_map, timestamp=now)` → `ConfidenceFusionEngine.evaluate(factors)` → `EventEngine.process_detection(matching_det, gps, ...)` → `EdgePipeline._queue_event(...)`.

### Root Cause of `BUG-002`
1. `TemporalValidator.update_frame()` confirms a candidate track **once** when `consecutive_frames >= 5`, `track_age_frames >= 15`, and `track_age_seconds <= 3.0`, setting `cand.is_confirmed = True` and returning `[cand]` only on the confirmation frame.
2. `EdgePipeline._process_frame()` (`edge/main.py`) called `event_engine.process_detection(matching_det, gps, ...)` **once** with that confirmed detection, against an `EventEngine` initialized with `min_observations=settings.event_min_observations` (`2`).
3. `EventEngine.process_detection()` gated again on `len(self._pending[key]) < self.min_observations` (`1 < 2`), returning `None` and dropping the confirmed defect.
4. Additionally, `EventEngine._pending` and `_last_emit` were keyed by `class_name` alone (ignoring `track_id`), and cooldown checked `now - self._last_emit.get(key, 0.0) < self.temporal_window`, meaning two independent tracks of the same class (e.g., two potholes) would suppress each other within `temporal_window`.

### Root Cause of `BUG-010`
1. `ByteTrackEngine._absorb_bytetrack()` declared a local dictionary `bt_map: dict[int, int] = {}` inside the method, resetting ByteTrack-to-internal ID mappings on every frame.
2. `ByteTrackEngine._match_to_existing()` matched detections strictly by best IoU with zero `det.class_name == track.class_name` guard.
3. `_prune_lost()` removed expired entries from `self._tracks` without cleaning stale ByteTrack ID mappings, and `ByteTrackEngine` had no `reset()` method to clear identity state upon tracker reinitialization.

### Pre-Fix Reproduction Evidence
Executed deterministic Python reproduction against unedited source before making changes:
- `BUG-002`: `15` frames of `pothole` (`track_id=1`) passed through `TemporalValidator` → `EventEngine(min_observations=2)`: `TemporalValidator` logged `CONFIRMED` on frame 15, and `EventEngine` returned `None` (`actual: 0` emitted events vs `expected: 1`).
- `BUG-010a` (IoU fallback): `car` at `(50,50,150,150)` received `track_id=1`, followed on frame 2 by overlapping `person` at `(52,52,152,152)` which inherited `track_id=1` (`1 1`).
- `BUG-010b` (`_absorb_bytetrack` with mock `BYTETracker` returning constant `bt_id=77`): Frame 1 assigned `track_id=1`, Frame 2 reassigned `track_id=2` (`1 2`).

---

## C. Code Changes

| File Path | Exact Change | Reason | Related IDs |
|---|---|---|---|
| `edge/events/engine.py` | Keyed `_pending` and `_last_emit` by `tuple[str, int \| None]` (`(class_name, track_id)`). Added keyword-only parameters `temporally_confirmed: bool = False`, `observation_count: int \| None = None`, `confirmed_confidence: float \| None = None`, and `timestamp: float \| None = None` to `process_detection()`. Changed cooldown guard to explicit `last_emit is not None`. | Bypass redundant `min_observations` gate only when `temporally_confirmed=True` while preserving `min_observations` for direct callers; isolate cooldown/observations per `track_id` without cross-track suppression. | `BUG-002`, `FE-EDGE-011`, `FE-EDGE-012` |
| `edge/main.py` | In `_process_frame()`, matched `matching_det` by both `d.track_id == cand.track_id` and `d.class_name == cand.class_name`, and passed `temporally_confirmed=True, observation_count=cand.frame_count, confirmed_confidence=cand.average_confidence, timestamp=now` to `event_engine.process_detection(...)`. | Propagate `TemporalValidator` + `ConfidenceFusionEngine` confirmation truthfully into `EventEngine` using the frame's timestamp and accumulated frame count. | `BUG-002`, `FE-EDGE-011`, `FE-EDGE-012` |
| `edge/tracking/bytetrack_engine.py` | Added persistent `self._bt_id_map: dict[tuple[int, str], int]`; added `reset()` method; enforced `if det.class_name != track.class_name: continue` in `_match_to_existing()`; keyed `_absorb_bytetrack()` mappings by `(bt_id, det.class_name)` via `self._bt_id_map`; pruned `_bt_id_map` entries in `_prune_lost()`; removed dead `track.lost += 0` loop and unused local `import time`. | Persist track identities across frames in ByteTrack mode, prevent cross-class identity leakage in both modes, prune expired mappings cleanly without premature deletion, and support safe tracker reset. | `BUG-010`, `FE-EDGE-010` |
| `edge/tests/test_temporal_tracking_p0_05.py` | *(New file)* Added 12 behavioral regression tests covering `TemporalValidator -> EventEngine`, direct callers, ByteTrack persistence, class mismatch, multi-object tracking, expiry, reset, IoU fallback, and `EdgePipeline._process_frame()`. | Establish automated non-regression coverage for all TASK-P0-05 acceptance criteria without external camera/weight dependencies. | `TASK-P0-05`, `QA-ED-06` |

---

## D. Technical Explanation
1. **Temporal confirmation reaching `EventEngine`:** `EdgePipeline._process_frame()` runs `TemporalValidator.update_frame()` (`min_consecutive_frames=5, min_track_age_frames=15, window_seconds=3.0`) and `ConfidenceFusionEngine.evaluate()`. Only newly confirmed candidates reaching `action != "REJECT"` call `event_engine.process_detection(..., temporally_confirmed=True, observation_count=cand.frame_count, confirmed_confidence=cand.average_confidence, timestamp=now)`. `EventEngine` accepts `temporally_confirmed=True` directly without requiring a second observation count, while `temporally_confirmed=False` preserves the full `min_observations` sliding-window check for direct callers (`edge/tests/test_events.py`, `scripts/test_full_flow.py`).
2. **Duplicate prevention:** First, `TemporalValidator` emits each `track_id` at most once per active lifetime (`if not cand.is_confirmed`). Second, `EventEngine` maintains cooldown per `(class_name, track_id)` in `self._last_emit`; repeated submissions of the same confirmed `track_id` within `temporal_window` return `None`. Separate tracks of the same class (`track_id=1` vs `track_id=2`) maintain distinct keys and do not suppress each other.
3. **Track identity persistence:** `ByteTrackEngine` stores `self._bt_id_map: dict[tuple[int, str], int]` across `process()` calls so recurring ByteTrack IDs resolve to the same internal `Track.track_id` across frames, updating `frame_count`, `last_seen`, `last_bbox`, and `trajectory` without double-counting `_cumulative`.
4. **Class matching enforcement:** `_match_to_existing()` rejects candidate pairings where `det.class_name != track.class_name`. `_absorb_bytetrack()` maps `(bt_id, det.class_name)` tuples so even if class-agnostic `BYTETracker` reuses a numeric `bt_id` on an overlapping object of another class, the other class receives a separate internal `track_id`.
5. **Expiry and reset:** `_prune_lost()` deletes `Track` entries and their matching `_bt_id_map` keys strictly when `track.lost >= self._max_lost`, preserving interrupted tracks up to `max_lost - 1` missed frames. `reset()` empties `_tracks`, `_bt_id_map`, `_cumulative`, resets `_next_id = 1` and `_bytetrack_failed = False`, and calls `_bytetrack.reset()` if available or clears `_bytetrack = None`.
6. **Intentionally unchanged:** Severity base scores, confidence thresholds, model paths, backend ingestion APIs, database schema, and congestion-weighted repair priority (`TASK-P3-02`) were preserved unchanged.

---

## E. Regression Tests

| Test | Expected behavior | Actual result | Status |
|---|---|---|---|
| `test_01_confirmed_track_emits_single_event` | 15-frame confirmed pothole emits 1 `Event` (`POTHOLE`, `track_id=1`, `observations=15`, `CRITICAL`) | Emitted 1 `Event` with matching fields & severity | `PASSED` |
| `test_02_unconfirmed_detection_produces_no_premature_event` | 6-frame short track & unconfirmed single call emit 0 events | Returned `[]` and `None` | `PASSED` |
| `test_03_cooldown_and_validation_prevent_duplicate_events_for_same_track` | Same confirmed `track_id=4` over 25 frames + 3 replays emits only 1 event | Emitted 1 event total; replays returned `None` | `PASSED` |
| `test_04_independent_confirmed_tracks_emit_separate_events` | Two simultaneous confirmed pothole tracks (`11`, `12`) emit 2 distinct events | Emitted 2 events with `track_id` `{11, 12}` | `PASSED` |
| `test_05_direct_event_engine_caller_keeps_min_observations_threshold` | Untracked (`track_id=None`, `temporally_confirmed=False`) needs 2 calls then enters cooldown | 1st `None`, 2nd `Event`, 3rd `None` | `PASSED` |
| `test_06_bytetrack_identity_persists_across_consecutive_frames` | Mock `bt_id=42` across 4 frames keeps `track_id=1`, `frame_count=4`, `cumulative={"pothole": 1}` | Matched all assertions | `PASSED` |
| `test_07_class_mismatch_never_inherits_track_id` | Overlapping `person`/`pothole` never inherit prior `car` ID in IoU or ByteTrack mode | Assigned distinct IDs (`1` and `2`) preserving classes | `PASSED` |
| `test_08_multiple_simultaneous_objects_get_distinct_identities` | 3 simultaneous objects (`car`, `person`, `pothole`) receive 3 stable unique IDs | 3 unique IDs identical across frame 1 & 2 | `PASSED` |
| `test_09_track_expiry_prunes_stale_mappings_without_dropping_active_tracks` | Missing `lost=2 < 3` recovers original `bus` ID; missing `lost=3` prunes `_tracks` & `_bt_id_map` | Recovered at `lost=2`; pruned at `lost=3`, fresh ID on return | `PASSED` |
| `test_10_tracker_reset_clears_all_state_and_mappings` | `reset()` clears tracks, counts, `_bt_id_map`, invokes handle `reset()` | Clean fresh `track_id=1` with `pothole` & `frame_count=1` | `PASSED` |
| `test_11_fallback_iou_tracking_works_without_bytetrack` | Pure IoU fallback tracks, expires, and resets cleanly when `_bytetrack_failed=True` | Matched all assertions | `PASSED` |
| `test_12_edge_pipeline_process_frame_end_to_end_single_confirmed_event` | `EdgePipeline._process_frame` across 20 asphalt frames emits 1 confirmed event | Queued 1 event (`track_id=1`, `track_age_frames=15`) | `PASSED` |
| Existing `edge/tests/test_events.py` (`9` tests) | Tracker, IoU, `EventEngine` direct calls, NMEA GPS pass | `9/9 PASSED` | `PASSED` |
| Existing `edge/tests/test_edge_hardening.py` (`14` tests) | Classes, camera factory, cumulative tracking, GPS, evidence, severity boost pass | `14/14 PASSED` | `PASSED` |
| `edge/tests/test_classification_v2/3/4.py` | Load `.pt` weights & classify | `ModuleNotFoundError: No module named 'torch'` at collection | `BLOCKED` |

---

## F. Verification Commands

1. **Targeted TASK-P0-05 suite:**
   - Command: `.venv/bin/pytest edge/tests/test_temporal_tracking_p0_05.py -v`
   - Exit code: `0`
   - Result: `12 passed in 0.25s`
2. **All non-ML Edge tests:**
   - Command: `.venv/bin/pytest edge/tests/test_events.py edge/tests/test_edge_hardening.py edge/tests/test_temporal_tracking_p0_05.py -v`
   - Exit code: `0`
   - Result: `35 passed in 0.26s`
3. **Full `edge/tests/` discovery:**
   - Command: `.venv/bin/pytest edge/tests/ -v`
   - Exit code: `2` (collection interrupted)
   - Result: `35 items` collected + `3 errors` during collection (`test_classification_v2.py`, `test_classification_v3.py`, `test_classification_v4.py` fail importing `torch`).
4. **Python syntax compilation & Ruff checks:**
   - Command: `.venv/bin/python -m py_compile edge/events/engine.py edge/tracking/bytetrack_engine.py edge/main.py edge/tests/test_temporal_tracking_p0_05.py` → Exit code: `0`.
   - Command: `.venv/bin/ruff check edge/tests/test_temporal_tracking_p0_05.py` → Exit code: `0` (`All checks passed!`).
   - Command: `.venv/bin/ruff check edge/events/engine.py edge/tracking/bytetrack_engine.py edge/main.py` → Exit code: `1` (`19` pre-existing lint items such as `I001`, `F401 uuid`, `BLE001`, `RUF012`, `S112` on untouched lines; `0` new lint errors in TASK-P0-05 changes).

---

## G. Limitations and Remaining Risks
- **Missing ML / Tracker Runtime Packages:** `torch`, `ultralytics`, and optional `byte_tracker` (`bytetrack`) are not installed in `.venv`, blocking `test_classification_v2/3/4.py` and real `BYTETracker` runtime execution (ByteTrack behavior was verified against a deterministic mock implementing `update(dets_np, img_info, img_size)` + `tlwh`/`track_id` and `reset()`).
- **Missing Model Weights & Video Assets:** Zero `.pt`/`.onnx` model weights exist under `models/`, and camera/video hardware streams were not run.
- **Note on `_absorb_bytetrack()` IoU association edge case:** In `_absorb_bytetrack()`, if a real class-agnostic `BYTETracker` produces only 1 predicted box for 2 tightly overlapping objects of different classes in the exact same frame, `map_key = (bt_id, det.class_name)` prevents cross-class ID contamination, though one object may remain unassociated on that frame unless ByteTrack emits two boxes. Also, after `TemporalValidator.purge_timeout_seconds` (4.0s) or `EventEngine.temporal_window` (3.0s) elapses while a vehicle is stopped for longer than the window over the same track, re-confirmation follows the configured temporal window policy.

---

## H. Tracker Updates
- [FEATURE_IMPLEMENTATION_TRACKER.md](file:///Users/arpit/Desktop/SIH/SIH/project-tracker/FEATURE_IMPLEMENTATION_TRACKER.md): Updated `FE-EDGE-010`, `FE-EDGE-011`, and `FE-EDGE-012` → `DONE — TESTED` (`90%`, `PASSED` unit/mock suite; live weights/camera pending).
- [BUG_AND_ISSUE_TRACKER.md](file:///Users/arpit/Desktop/SIH/SIH/project-tracker/BUG_AND_ISSUE_TRACKER.md): Updated `BUG-002` → `FIXED & VERIFIED (UNIT / PIPELINE MOCK)` and `BUG-010` → `FIXED & VERIFIED (UNIT / MOCK-BT & IOU)`.
- [IMPLEMENTATION_ROADMAP.md](file:///Users/arpit/Desktop/SIH/SIH/project-tracker/IMPLEMENTATION_ROADMAP.md): Updated `TASK-P0-05` → `DONE — TESTED` (with explicit unit/mock scope).
- [TESTING_AND_QA_TRACKER.md](file:///Users/arpit/Desktop/SIH/SIH/project-tracker/TESTING_AND_QA_TRACKER.md): Updated `QA-ED-01..04` dates and added `QA-ED-06` (`12/12 PASSED`).
- [PROJECT_MASTER_TRACKER.md](file:///Users/arpit/Desktop/SIH/SIH/project-tracker/PROJECT_MASTER_TRACKER.md): Recalculated `113`-feature counts (`DONE — TESTED`: `8 → 11`, `PARTIAL`: `64 → 62`, `FAILED`: `7 → 6`), weighted score `42.9% → 44.4%`, official SIH verified completion unchanged at `0.0%` (`0/22`), open critical bugs `3 → 2`, total open/partial bugs `20 → 18`.
- [RELEASE_READINESS.md](file:///Users/arpit/Desktop/SIH/SIH/project-tracker/RELEASE_READINESS.md): Updated `RG-02` and `RG-05` evidence (`35/35` non-ML Edge tests pass; `NO-GO` preserved due to missing weights, PostGIS, CI lint, etc.).
- [CHANGELOG.md](file:///Users/arpit/Desktop/SIH/SIH/project-tracker/CHANGELOG.md): Added entry `[CHG-2026-12-21-01]`.

---

## I. Git Safety
- **Branch:** `main` (base commit `8ed7324`, unchanged)
- **Modified by TASK-P0-05:** `edge/events/engine.py`, `edge/tracking/bytetrack_engine.py`, `edge/main.py`, and 7 `project-tracker/*.md` files.
- **New files by TASK-P0-05:** `edge/tests/test_temporal_tracking_p0_05.py`, `project-tracker/reports/TASK_P0_05_EXECUTION_REPORT.md`.
- **Preservation:** No `git commit`, `git push`, `git reset`, `git clean`, or database reset was executed; all pre-existing uncommitted TASK 1–4 edits and relocated `doc/` files were preserved intact.

---

## J. Final Acceptance Checklist

| # | Criterion | Status | Evidence |
|---|---|---|---|
| 1 | A temporally confirmed pothole track produces exactly one event | **PASS** | `test_01_confirmed_track_emits_single_event`, `test_12_edge_pipeline_process_frame_end_to_end_single_confirmed_event` |
| 2 | Unconfirmed detections do not generate premature events | **PASS** | `test_02_unconfirmed_detection_produces_no_premature_event` |
| 3 | Event cooldown prevents duplicate events for the same track | **PASS** | `test_03_cooldown_and_validation_prevent_duplicate_events_for_same_track`, `test_12` |
| 4 | Separate confirmed tracks can generate separate events | **PASS** | `test_04_independent_confirmed_tracks_emit_separate_events` |
| 5 | ByteTrack identity mappings persist correctly across frames | **PASS** *(mock `BYTETracker` + IoU)* | `test_06_bytetrack_identity_persists_across_consecutive_frames`, `test_events.py` |
| 6 | Different object classes cannot inherit one another's track identity | **PASS** | `test_07_class_mismatch_never_inherits_track_id` |
| 7 | Track expiry and tracker reset do not leave stale mappings | **PASS** | `test_09_track_expiry_prunes_stale_mappings_without_dropping_active_tracks`, `test_10_tracker_reset_clears_all_state_and_mappings` |
| 8 | Fallback tracking remains compatible without ByteTrack package | **PASS** | `test_11_fallback_iou_tracking_works_without_bytetrack`, `test_events.py` |
| 9 | Relevant existing Edge tests still pass | **PASS** | `test_events.py` (`9/9`) + `test_edge_hardening.py` (`14/14`) |
| 10 | New regression tests pass | **PASS** | `test_temporal_tracking_p0_05.py` (`12/12`) |
| 11 | All required project trackers and changelog are updated | **PASS** | All 7 tracker `.md` files + `TASK_P0_05_EXECUTION_REPORT.md` updated & consistent |

*(Note: Direct non-TemporalValidator `EventEngine` callers also verified via `test_05_direct_event_engine_caller_keeps_min_observations_threshold`. End-to-end live camera/YOLO weight execution remains `BLOCKED` under `BUG-001`.)*

---

## K. Recommended Next Task
- **Next Recommended Task:** **`TASK-P0-06`** — Fix `ContinuousSensingService` Crashes (`BUG-011`: missing `evidence_url` argument in `process_verification()` and string `route_id` UUID FK error), remaining `issues.py` `chunk_id` post-query pagination (`BUG-013`), `.dockerignore:10` excluding `models/` for `Dockerfile.edge:21` (`BUG-007`), and `scripts/seed_demo.py` bash-script syntax mismatch (`BUG-019`).
- `TASK-P0-06` is the final P0 item before moving into P1 dependencies (`TASK-P1-01` model weights & classifier wiring).

---

## L. User Handoff
- **Changed Files:** [engine.py](file:///Users/arpit/Desktop/SIH/SIH/edge/events/engine.py), [bytetrack_engine.py](file:///Users/arpit/Desktop/SIH/SIH/edge/tracking/bytetrack_engine.py), [main.py](file:///Users/arpit/Desktop/SIH/SIH/edge/main.py), [test_temporal_tracking_p0_05.py](file:///Users/arpit/Desktop/SIH/SIH/edge/tests/test_temporal_tracking_p0_05.py), 7 `project-tracker/*.md` files, and this report.
- **Exact Report File Path:** `project-tracker/reports/TASK_P0_05_EXECUTION_REPORT.md`
- **Test Summary:** `35/35` non-ML Edge tests (`12/12` new TASK-P0-05 + `23/23` existing) PASSED via `.venv/bin/pytest`; `py_compile` exited `0`; `ruff check` passed `0` errors on the new test file (`19` pre-existing items in the 3 edited Edge source files); `test_classification_v2/3/4.py` are `BLOCKED` due to missing `torch`.
- **Verdict:** **TASK-P0-05 code fixes, regression tests, tracker updates, and execution report are complete** within unit/pipeline-mock scope; live camera & `.pt` model verification remain blocked under `BUG-001` (`TASK-P1-01`). Ready for review before approving `TASK-P0-06`.
