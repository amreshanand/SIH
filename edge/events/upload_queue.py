from __future__ import annotations

import json
import random
import time
from pathlib import Path
from typing import Any

from edge.utils.logger import log

QUEUE_FILE = "data/events_queue.json"
MAX_RETRIES = 5
RETRY_DELAYS = [1, 2, 5, 10, 30]
BATCH_SIZE = 10
DEFAULT_MAX_STATE_HISTORY = 2000

PENDING = "PENDING"
UPLOADING = "UPLOADING"
UPLOADED = "UPLOADED"
FAILED = "FAILED"
DEAD_LETTER = "DEAD_LETTER"

_DEAD_LETTER_META_KEYS = (
    "_rejected",
    "_retry_attempts",
    "_failed_at",
    "_failure_reason",
    "_last_error",
)


def prepare_event_payload(event_data: dict[str, Any]) -> dict[str, Any]:
    """Return a clean copy of queued event data without queue-internal `_` metadata."""
    return {k: v for k, v in event_data.items() if not str(k).startswith("_")}


def _with_jitter(delay: float) -> float:
    return delay * (0.9 + random.random() * 0.2)


class EventUploadQueue:
    """Persistent, crash-safe event queue with a clear per-event state machine.

    States: PENDING -> UPLOADING -> UPLOADED
                               -> FAILED -> (retry) -> PENDING
                               -> (max retries) -> DEAD_LETTER
    4xx responses are routed straight to DEAD_LETTER (validation errors never
    benefit from retrying).
    """

    def __init__(
        self,
        queue_file: str = QUEUE_FILE,
        max_retries: int = MAX_RETRIES,
        max_state_history: int = DEFAULT_MAX_STATE_HISTORY,
    ) -> None:
        self._queue_file = Path(queue_file)
        self._pending: list[dict[str, Any]] = []
        self._retry_counts: dict[str, int] = {}
        self._retry_timestamps: dict[str, float] = {}
        self._states: dict[str, str] = {}
        self._dead_letters: list[dict[str, Any]] = []
        self._max_retries = max(1, max_retries)
        self._max_state_history = max(10, max_state_history)
        self._load_from_disk()

    def enqueue(self, event_data: dict[str, Any]) -> None:
        event_id = event_data.get("event_id", "unknown")
        if self._states.get(event_id) == UPLOADED:
            return
        self._retry_counts[event_id] = 0
        self._retry_timestamps[event_id] = time.time()
        self._states.pop(event_id, None)
        self._states[event_id] = PENDING
        self._pending = [e for e in self._pending if e.get("event_id") != event_id]
        self._pending.append(dict(event_data))
        self._prune_states()
        log.info("[QUEUE] Enqueued: %s (total pending: %d)", event_id, len(self._pending))
        self._save_to_disk()

    def update_event(self, event_id: str, updates: dict[str, Any]) -> bool:
        """Merge field updates (e.g. uploaded remote evidence_url) into a pending item and persist."""
        updated = False
        for item in self._pending:
            if item.get("event_id") == event_id:
                item.update(updates)
                updated = True
        if updated:
            self._save_to_disk()
        return updated

    def dequeue_batch(self, max_batch: int = BATCH_SIZE) -> list[dict[str, Any]]:
        now = time.time()
        ready = []
        for item in self._pending:
            eid = item.get("event_id", "unknown")
            ts = self._retry_timestamps.get(eid, 0)
            if ts <= now:
                self._states[eid] = UPLOADING
                ready.append(dict(item))
            if len(ready) >= max_batch:
                break
        return ready

    def mark_success(self, event_ids: list[str]) -> None:
        id_set = set(event_ids)
        self._pending = [e for e in self._pending if e.get("event_id") not in id_set]
        for eid in event_ids:
            self._retry_counts.pop(eid, None)
            self._retry_timestamps.pop(eid, None)
            self._states.pop(eid, None)
            self._states[eid] = UPLOADED
        self._prune_states()
        self._save_to_disk()

    def _move_to_dead_letters(
        self,
        event_id: str,
        *,
        attempts: int,
        reason: str | None = None,
        rejected: bool = False,
    ) -> None:
        existing_ids = {dl.get("event_id") for dl in self._dead_letters}
        moved_any = False
        remaining: list[dict[str, Any]] = []
        now = time.time()
        for e in self._pending:
            if e.get("event_id") == event_id:
                if event_id not in existing_ids:
                    dl_record: dict[str, Any] = {
                        **e,
                        "_retry_attempts": attempts,
                        "_failed_at": now,
                    }
                    if rejected:
                        dl_record["_rejected"] = True
                    if reason:
                        dl_record["_failure_reason"] = reason
                    self._dead_letters.append(dl_record)
                    existing_ids.add(event_id)
                moved_any = True
            else:
                remaining.append(e)
        self._pending = remaining
        if not moved_any and event_id not in existing_ids:
            fallback: dict[str, Any] = {
                "event_id": event_id,
                "_retry_attempts": attempts,
                "_failed_at": now,
            }
            if rejected:
                fallback["_rejected"] = True
            if reason:
                fallback["_failure_reason"] = reason
            self._dead_letters.append(fallback)

    def mark_failed(self, event_id: str, reason: str | None = None) -> bool:
        count = self._retry_counts.get(event_id, 0) + 1
        self._retry_counts[event_id] = count
        if count >= self._max_retries:
            self._move_to_dead_letters(
                event_id, attempts=count, reason=reason, rejected=False
            )
            self._retry_counts.pop(event_id, None)
            self._retry_timestamps.pop(event_id, None)
            self._states.pop(event_id, None)
            self._states[event_id] = DEAD_LETTER
            self._prune_states()
            log.warning("[QUEUE] Dead-lettered %s after %d retries", event_id, count)
        else:
            delay = RETRY_DELAYS[min(count - 1, len(RETRY_DELAYS) - 1)]
            self._retry_timestamps[event_id] = time.time() + _with_jitter(delay)
            self._states[event_id] = FAILED
            if reason:
                for item in self._pending:
                    if item.get("event_id") == event_id:
                        item["_last_error"] = reason
            log.warning("[QUEUE] Retry %d/%d for %s in %.1fs", count, self._max_retries, event_id, delay)
        self._save_to_disk()
        return count < self._max_retries

    def dead_letter(self, event_id: str, reason: str | None = None) -> None:
        """Route a permanently-rejected event out of the retry loop."""
        attempts = self._retry_counts.get(event_id, 0) + 1
        self._move_to_dead_letters(
            event_id, attempts=attempts, reason=reason, rejected=True
        )
        self._retry_counts.pop(event_id, None)
        self._retry_timestamps.pop(event_id, None)
        self._states.pop(event_id, None)
        self._states[event_id] = DEAD_LETTER
        self._prune_states()
        log.warning("[QUEUE] Dead-lettered %s (rejected by backend)", event_id)
        self._save_to_disk()

    def requeue_dead_letters(self) -> int:
        """Re-queue dead letters (e.g. after a backend fix) — returns count."""
        count = 0
        pending_ids = {e.get("event_id") for e in self._pending}
        now = time.time()
        for e in list(self._dead_letters):
            cleaned = {k: v for k, v in e.items() if k not in _DEAD_LETTER_META_KEYS}
            eid = cleaned.get("event_id", "unknown")
            self._retry_counts[eid] = 0
            self._retry_timestamps[eid] = now
            self._states[eid] = PENDING
            if eid not in pending_ids:
                self._pending.append(cleaned)
                pending_ids.add(eid)
            self._dead_letters.remove(e)
            count += 1
        if count:
            self._save_to_disk()
        return count

    @property
    def dead_letters(self) -> list[dict[str, Any]]:
        """Read-only copy of dead-letter records for inspection/testing."""
        return [dict(dl) for dl in self._dead_letters]

    def _prune_states(self) -> None:
        """Keep `_states` bounded without removing active pending/dead-letter/retry entries."""
        if len(self._states) <= self._max_state_history:
            return
        protected = (
            {e.get("event_id") for e in self._pending}
            | {e.get("event_id") for e in self._dead_letters}
            | set(self._retry_counts.keys())
        )
        for status_target in (UPLOADED, DEAD_LETTER):
            for eid in list(self._states.keys()):
                if len(self._states) <= self._max_state_history:
                    return
                if eid in protected:
                    continue
                if self._states.get(eid) == status_target:
                    del self._states[eid]

    @property
    def pending_count(self) -> int:
        return len(self._pending)

    @property
    def dead_letter_count(self) -> int:
        return len(self._dead_letters)

    def state(self, event_id: str) -> str:
        return self._states.get(event_id, "UNKNOWN")

    def _save_to_disk(self) -> None:
        try:
            self._queue_file.parent.mkdir(parents=True, exist_ok=True)
            payload = {
                "pending": self._pending,
                "dead_letters": self._dead_letters,
                "retry_counts": {k: v for k, v in self._retry_counts.items()},
                "retry_timestamps": {k: v for k, v in self._retry_timestamps.items()},
                "states": {k: v for k, v in self._states.items()},
            }
            tmp = self._queue_file.with_suffix(".json.tmp")
            with open(tmp, "w") as f:
                json.dump(payload, f)
            tmp.replace(self._queue_file)
        except Exception as e:
            log.warning("[QUEUE] Failed to persist: %s", e)

    def _load_from_disk(self) -> None:
        if not self._queue_file.exists():
            return
        try:
            with open(self._queue_file) as f:
                payload = json.load(f)
            self._pending = payload.get("pending", [])
            self._dead_letters = payload.get("dead_letters", [])
            self._retry_counts = {**payload.get("retry_counts", {})}
            self._retry_timestamps = {k: float(v) for k, v in payload.get("retry_timestamps", {}).items()}
            self._states = {**payload.get("states", {})}
            now = time.time()
            for e in self._pending:
                eid = e.get("event_id", "unknown")
                if self._states.get(eid) in (None, UPLOADING):
                    self._states[eid] = (
                        FAILED if self._retry_timestamps.get(eid, 0) > now else PENDING
                    )
            self._prune_states()
            log.info("[QUEUE] Restored %d pending + %d dead-letter events", len(self._pending), len(self._dead_letters))
        except Exception as e:
            # Never silently drop confirmed events: back up the corrupt file.
            backup = self._queue_file.with_suffix(".json.corrupt")
            try:
                self._queue_file.replace(backup)
                log.error("[QUEUE] Queue file was corrupt — moved to %s", backup)
            except Exception:
                pass
            self._pending = []
            self._dead_letters = []
