import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import {
  computeBackoffDelay,
  createWSClientController,
  type SocketLike,
  type WSControllerSnapshot,
} from "../lib/wsClientController";

class FakeSocket implements SocketLike {
  readyState = 0;
  url: string;
  sent: string[] = [];
  closedWith: number[] = [];
  onopen: ((ev: unknown) => void) | null = null;
  onmessage: ((ev: { data: string }) => void) | null = null;
  onerror: ((ev: unknown) => void) | null = null;
  onclose: ((ev: { code?: number; reason?: string }) => void) | null = null;

  constructor(url: string) {
    this.url = url;
  }

  send(data: string) {
    this.sent.push(data);
  }

  close(code?: number) {
    this.closedWith.push(code ?? 1000);
    this.readyState = 3;
  }

  triggerOpen() {
    this.readyState = 1;
    this.onopen?.({});
  }

  triggerMessage(payload: unknown) {
    this.onmessage?.({ data: JSON.stringify(payload) });
  }

  triggerClose(code = 1006) {
    this.readyState = 3;
    this.onclose?.({ code });
  }
}

test("WS controller omits credentials from URL, sends auth frame on open, and stays offline without token", () => {
  const sockets: FakeSocket[] = [];
  const snapshots: WSControllerSnapshot[] = [];
  let token: string | null = null;

  const ctrl = createWSClientController({
    channel: "events",
    wsBase: "ws://localhost:8000",
    getToken: () => token,
    createSocket: (url) => {
      const s = new FakeSocket(url);
      sockets.push(s);
      return s;
    },
    onSnapshot: (snap) => snapshots.push(snap),
    pollIntervalMs: 10000,
    pollStartDelayMs: 10000,
    heartbeatIntervalMs: 10000,
  });

  // Unauthenticated at boot -> never connects, stays offline
  assert.equal(sockets.length, 0);
  assert.equal(snapshots.at(-1)?.state, "offline");

  // Login event supplies JWT -> connects cleanly without ?token= in URL
  token = "jwt-secret-abc";
  ctrl.handleAuthChanged();
  assert.equal(sockets.length, 1);
  assert.equal(sockets[0].url, "ws://localhost:8000/api/ws/events");
  assert.equal(sockets[0].url.includes("token"), false);
  assert.equal(snapshots.at(-1)?.state, "connecting");

  // First-frame auth sent immediately on open; state waits for auth_ok
  sockets[0].triggerOpen();
  assert.deepEqual(JSON.parse(sockets[0].sent[0]), { type: "auth", token: "jwt-secret-abc" });
  assert.equal(snapshots.at(-1)?.state, "connecting");

  sockets[0].triggerMessage({ type: "auth_ok", role: "ADMIN" });
  assert.equal(snapshots.at(-1)?.state, "live");
  assert.equal(snapshots.at(-1)?.attempt, 0);

  ctrl.dispose();
});

test("WS controller halts infinite retries on 1008 auth rejection until auth changes", () => {
  const sockets: FakeSocket[] = [];
  const snapshots: WSControllerSnapshot[] = [];
  let token: string | null = "expired-jwt";

  const ctrl = createWSClientController({
    channel: "notifications",
    wsBase: "ws://localhost:8000",
    getToken: () => token,
    createSocket: (url) => {
      const s = new FakeSocket(url);
      sockets.push(s);
      return s;
    },
    onSnapshot: (snap) => snapshots.push(snap),
    pollIntervalMs: 10000,
    pollStartDelayMs: 10000,
    heartbeatIntervalMs: 10000,
  });

  sockets[0].triggerOpen();
  sockets[0].triggerMessage({ type: "error", detail: "Authentication failed" });
  sockets[0].triggerClose(1008);

  assert.equal(snapshots.at(-1)?.state, "offline");
  assert.equal(sockets.length, 1);

  // Re-login clears auth lock and reconnects cleanly
  token = "fresh-jwt";
  ctrl.handleAuthChanged();
  assert.equal(sockets.length, 2);
  ctrl.dispose();
});

test("WS fallback polling NEVER forces live state and polls channel-specific endpoint", async () => {
  const sockets: FakeSocket[] = [];
  const snapshots: WSControllerSnapshot[] = [];
  let eventPolls = 0;
  let busPolls = 0;

  const ctrl = createWSClientController({
    channel: "buses",
    wsBase: "ws://localhost:8000",
    getToken: () => "jwt-user",
    createSocket: (url) => {
      const s = new FakeSocket(url);
      sockets.push(s);
      return s;
    },
    onSnapshot: (snap) => snapshots.push(snap),
    pollers: {
      events: async () => {
        eventPolls += 1;
        return [];
      },
      buses: async () => {
        busPolls += 1;
        return [{ type: "telemetry", id: "BUS-001:1", bus_id: "BUS-001" }];
      },
    },
    baseDelayMs: 5000,
    jitterFn: () => 0,
    pollStartDelayMs: 10,
    pollIntervalMs: 15,
    heartbeatIntervalMs: 10000,
  });

  // Simulate abrupt backend disconnect -> enters reconnecting and starts polling buses ONLY
  sockets[0].triggerClose(1006);
  assert.equal(snapshots.at(-1)?.state, "reconnecting");

  await new Promise((r) => setTimeout(r, 45));
  assert.ok(busPolls >= 1, "buses channel should poll bus telemetry only");
  assert.equal(eventPolls, 0, "buses channel must never poll /api/events");
  assert.equal(snapshots.at(-1)?.state, "reconnecting", "fallback must NOT fake state='live'");

  ctrl.dispose();
});

test("WS controller deduplicates messages, recovers on reconnect, increments messageSeq past 100, and cleans up", async () => {
  const sockets: FakeSocket[] = [];
  const snapshots: WSControllerSnapshot[] = [];
  const received: string[] = [];

  assert.equal(computeBackoffDelay(0, 1000, 30000, 0), 1000);
  assert.equal(computeBackoffDelay(3, 1000, 30000, 25), 8025);
  assert.equal(computeBackoffDelay(10, 1000, 30000, 0), 30000);

  const ctrl = createWSClientController({
    channel: "events",
    wsBase: "ws://localhost:8000",
    getToken: () => "jwt-user",
    createSocket: (url) => {
      const s = new FakeSocket(url);
      sockets.push(s);
      return s;
    },
    onSnapshot: (snap) => snapshots.push(snap),
    onMessage: (m) => received.push(String(m.event_id ?? "")),
    baseDelayMs: 15,
    jitterFn: () => 0,
    pollIntervalMs: 10000,
    pollStartDelayMs: 10000,
    heartbeatIntervalMs: 10000,
  });

  sockets[0].triggerOpen();
  sockets[0].triggerMessage({ type: "auth_ok" });

  // Duplicate event_id delivered twice -> accepted once
  sockets[0].triggerMessage({ type: "new_event", event_id: "EVT-DUP-WS" });
  sockets[0].triggerMessage({ type: "new_event", event_id: "EVT-DUP-WS" });
  assert.deepEqual(received, ["EVT-DUP-WS"]);

  // Deliver >100 unique events: array caps at 100 while messageSeq keeps rising cleanly
  for (let i = 0; i < 105; i++) {
    sockets[0].triggerMessage({ type: "new_event", event_id: `EVT-SEQ-${i}` });
  }
  assert.equal(ctrl.getSnapshot().messages.length, 100);
  assert.equal(ctrl.getSnapshot().messageSeq, 106);

  // Backend restart -> automatic reconnect + recovery back to live
  sockets[0].triggerClose(1001);
  assert.equal(ctrl.getSnapshot().state, "reconnecting");
  await new Promise((r) => setTimeout(r, 35));
  assert.equal(sockets.length, 2);
  sockets[1].triggerOpen();
  sockets[1].triggerMessage({ type: "auth_ok" });
  assert.equal(ctrl.getSnapshot().state, "live");

  // Unmount cleanup ignores late socket messages
  ctrl.dispose();
  const seqBeforeDispose = received.length;
  sockets[1].triggerMessage({ type: "new_event", event_id: "EVT-AFTER-DISPOSE" });
  assert.equal(received.length, seqBeforeDispose);
});

test("Main dashboard app/page.tsx uses messageSeq instead of messages.length for stats updates", () => {
  const pagePath = path.resolve(process.cwd(), "app/page.tsx");
  const src = fs.readFileSync(pagePath, "utf8");
  assert.match(src, /messageSeq/);
  assert.doesNotMatch(src, /\[messages\.length,\s*refreshStats\]/);
});
