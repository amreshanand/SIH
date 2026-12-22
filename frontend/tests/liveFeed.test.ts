import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import {
  createLiveFeedSubscription,
  INITIAL_LIVE_FEED_STATE,
  type LiveFeedClient,
  type LiveFeedState,
} from "../lib/liveFeedController";
import type { Event, Issue, StreamStatus } from "../types";

function makeEvent(overrides: Partial<Event> = {}): Event {
  return {
    id: "evt-uuid-1",
    event_id: "EVT-REAL-001",
    event_type: "POTHOLE",
    bus_id: "BUS-101",
    camera_id: null,
    severity: "HIGH",
    confidence: 0.91,
    latitude: 18.5318,
    longitude: 73.8428,
    evidence_url: "/evidence/real.jpg",
    metadata_json: { road_name: "FC Road" },
    source: "EDGE_AI",
    status: "NEW",
    created_at: "2026-12-18T10:00:00Z",
    updated_at: "2026-12-18T10:00:00Z",
    ...overrides,
  };
}

function makeIssue(overrides: Partial<Issue> = {}): Issue {
  return {
    id: "iss-uuid-1",
    issue_id: "RS-2026-REAL-001",
    issue_type: "POTHOLE",
    severity: "HIGH",
    confidence: 0.91,
    latitude: 18.5318,
    longitude: 73.8428,
    first_seen: "2026-12-18T10:00:00Z",
    last_seen: "2026-12-18T10:00:00Z",
    observation_count: 2,
    affected_road: "FC Road",
    department: "ROAD_MAINTENANCE",
    status: "OPEN",
    metadata_json: null,
    created_at: "2026-12-18T10:00:00Z",
    updated_at: "2026-12-18T10:00:00Z",
    ...overrides,
  };
}

function makeStreamStatus(overrides: Partial<StreamStatus> = {}): StreamStatus {
  return {
    running: true,
    source: "EDGE_CAMERA",
    bus_id: "BUS-101",
    camera: "CAM-01",
    fps: 18.5,
    ai_mode: "YOLO_ACTIVE",
    gps_mode: "GPSD",
    cameras: [{ camera_id: "CAM-01", camera_type: "FRONT", fps: 18.5 }],
    ...overrides,
  };
}

function makeStubTimers(fixedHandle = 123) {
  let tickCallback: (() => void) | null = null;
  let clearedHandle: unknown = null;

  const setIntervalFn = ((handler: TimerHandler) => {
    if (typeof handler === "function") {
      tickCallback = handler as () => void;
    }
    return fixedHandle;
  }) as unknown as typeof setInterval;

  const clearIntervalFn = ((handle?: number | ReturnType<typeof setInterval>) => {
    clearedHandle = handle;
  }) as unknown as typeof clearInterval;

  return {
    setIntervalFn,
    clearIntervalFn,
    triggerTick() {
      assert.ok(tickCallback !== null, "polling timer must be scheduled");
      tickCallback();
    },
    getClearedHandle() {
      return clearedHandle;
    },
  };
}

test("mounting and waiting never calls createEvent or creates synthetic events", async () => {
  let state: LiveFeedState = { ...INITIAL_LIVE_FEED_STATE };
  let createEventCalls = 0;
  const timers = makeStubTimers(123);

  const client: LiveFeedClient & { createEvent: () => Promise<void> } = {
    async createEvent() {
      createEventCalls += 1;
      throw new Error("createEvent must never be called from /live");
    },
    async getEvents() {
      return { events: [], total: 0 };
    },
    async getIssues() {
      return { issues: [], total: 0 };
    },
    async getIssue(id: string) {
      return makeIssue({ id });
    },
    async getStreamStatus() {
      return makeStreamStatus({ running: false, fps: 0, cameras: [] });
    },
  };

  const sub = createLiveFeedSubscription({
    client,
    onStateChange: (updater) => {
      state = updater(state);
    },
    pollIntervalMs: 5000,
    setIntervalFn: timers.setIntervalFn,
    clearIntervalFn: timers.clearIntervalFn,
  });

  await new Promise((r) => setTimeout(r, 10));
  assert.equal(createEventCalls, 0);
  assert.equal(state.loading, false);
  assert.deepEqual(state.events, []);
  assert.equal(state.eventsError, null);

  // Simulate multiple timer waits without backend data
  timers.triggerTick();
  timers.triggerTick();
  await new Promise((r) => setTimeout(r, 10));

  assert.equal(createEventCalls, 0);
  assert.deepEqual(state.events, []);
  assert.equal(state.activeIssue, null);

  sub.dispose();
  assert.equal(timers.getClearedHandle(), 123);
});

test("real backend events and WebSocket issue notifications appear cleanly", async () => {
  let state: LiveFeedState = { ...INITIAL_LIVE_FEED_STATE };
  const realEvent = makeEvent();
  const realIssue = makeIssue({ id: "iss-ws-99", issue_id: "RS-2026-0099" });
  const timers = makeStubTimers(1);

  const client: LiveFeedClient = {
    async getEvents() {
      return { events: [realEvent], total: 1 };
    },
    async getIssues() {
      return { issues: [makeIssue()], total: 1 };
    },
    async getIssue(id: string) {
      assert.equal(id, "iss-ws-99");
      return realIssue;
    },
    async getStreamStatus() {
      return makeStreamStatus();
    },
  };

  const sub = createLiveFeedSubscription({
    client,
    onStateChange: (updater) => {
      state = updater(state);
    },
    setIntervalFn: timers.setIntervalFn,
    clearIntervalFn: timers.clearIntervalFn,
  });

  await new Promise((r) => setTimeout(r, 10));
  assert.equal(state.events.length, 1);
  assert.equal(state.events[0].event_id, "EVT-REAL-001");
  assert.equal(state.streamStatus?.bus_id, "BUS-101");

  await sub.handleWebSocketMessage({ type: "issue_updated", issue_id: "iss-ws-99" });
  assert.equal(state.activeIssue?.issue_id, "RS-2026-0099");

  sub.dispose();
});

test("API failure surfaces honest errors without fallback synthetic events", async () => {
  let state: LiveFeedState = { ...INITIAL_LIVE_FEED_STATE };
  const timers = makeStubTimers(2);

  const client: LiveFeedClient = {
    async getEvents() {
      throw new Error("503 Service Unavailable");
    },
    async getIssues() {
      throw new Error("503 Service Unavailable");
    },
    async getIssue() {
      throw new Error("503 Service Unavailable");
    },
    async getStreamStatus() {
      throw new Error("Backend unreachable");
    },
  };

  const sub = createLiveFeedSubscription({
    client,
    onStateChange: (updater) => {
      state = updater(state);
    },
    setIntervalFn: timers.setIntervalFn,
    clearIntervalFn: timers.clearIntervalFn,
  });

  await new Promise((r) => setTimeout(r, 10));
  assert.equal(state.loading, false);
  assert.deepEqual(state.events, []);
  assert.equal(state.activeIssue, null);
  assert.match(state.eventsError || "", /503 Service Unavailable/);
  assert.match(state.streamError || "", /Backend unreachable/);

  sub.dispose();
});

test("dispose ignores late async API resolutions after unmount", async () => {
  let state: LiveFeedState = { ...INITIAL_LIVE_FEED_STATE };
  let resolveEvents!: (v: { events: Event[]; total: number }) => void;
  const timers = makeStubTimers(99);

  const client: LiveFeedClient = {
    getEvents() {
      return new Promise((resolve) => {
        resolveEvents = resolve;
      });
    },
    async getIssues() {
      return { issues: [], total: 0 };
    },
    async getIssue(id: string) {
      return makeIssue({ id });
    },
    async getStreamStatus() {
      return makeStreamStatus();
    },
  };

  const sub = createLiveFeedSubscription({
    client,
    onStateChange: (updater) => {
      state = updater(state);
    },
    setIntervalFn: timers.setIntervalFn,
    clearIntervalFn: timers.clearIntervalFn,
  });

  sub.dispose();
  assert.equal(timers.getClearedHandle(), 99);

  resolveEvents({ events: [makeEvent()], total: 1 });
  await new Promise((r) => setTimeout(r, 10));

  assert.equal(state.loading, true);
  assert.deepEqual(state.events, []);
});

test("live page source contains no synthetic ingestion loop or api.createEvent calls", () => {
  const candidates = [
    path.resolve(process.cwd(), "app/live/page.tsx"),
    path.resolve(process.cwd(), "frontend/app/live/page.tsx"),
  ];
  const livePagePath = candidates.find((p) => fs.existsSync(p));
  assert.ok(livePagePath, "Expected app/live/page.tsx to exist");
  const source = fs.readFileSync(livePagePath, "utf-8");

  assert.equal(source.includes("createEvent"), false, "live/page.tsx must not call createEvent");
  assert.equal(
    source.includes("CONTINUOUS_SENSING_SEQUENCE"),
    false,
    "live/page.tsx must not define hardcoded CONTINUOUS_SENSING_SEQUENCE"
  );
  assert.equal(
    source.includes("autoSensing"),
    false,
    "live/page.tsx must not auto-ingest events via autoSensing timer"
  );
});
