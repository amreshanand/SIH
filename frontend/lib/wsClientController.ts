/**
 * Framework-agnostic WebSocket synchronization & fallback controller.
 *
 * Guarantees:
 * - Authenticates via first-frame JSON `{ type: "auth", token }` (never exposes tokens in URLs).
 * - Preserves honest `"connecting" | "live" | "reconnecting" | "offline"` state (HTTP polling
 *   fallback NEVER masquerades as `"live"`).
 * - Polls channel-appropriate REST endpoints during fallback instead of broadcasting `/api/events`
 *   into unrelated channels (`buses`, `notifications`).
 * - Deduplicates repeated WebSocket / fallback deliveries cleanly across reconnects.
 * - Cleans up all sockets, timers, and listeners on `dispose()`.
 */

export interface WSMessage {
  type: string;
  [key: string]: unknown;
}

export type WSState = "connecting" | "live" | "reconnecting" | "offline";

export interface WSControllerSnapshot {
  messages: WSMessage[];
  state: WSState;
  attempt: number;
  messageSeq: number;
  error: string | null;
}

export interface SocketLike {
  readyState: number;
  onopen: ((ev: unknown) => void) | null;
  onmessage: ((ev: { data: string }) => void) | null;
  onerror: ((ev: unknown) => void) | null;
  onclose: ((ev: { code?: number; reason?: string }) => void) | null;
  send(data: string): void;
  close(code?: number): void;
}

export interface FallbackPollers {
  events?: () => Promise<WSMessage[]>;
  buses?: () => Promise<WSMessage[]>;
  notifications?: () => Promise<WSMessage[]>;
}

export interface WSControllerOptions {
  channel: string;
  wsBase: string;
  getToken: () => string | null;
  createSocket: (url: string) => SocketLike;
  onSnapshot: (snap: WSControllerSnapshot) => void;
  onMessage?: (msg: WSMessage) => void;
  pollers?: FallbackPollers;
  baseDelayMs?: number;
  maxDelayMs?: number;
  heartbeatIntervalMs?: number;
  staleAfterMs?: number;
  pollIntervalMs?: number;
  pollStartDelayMs?: number;
  jitterFn?: (attempt: number) => number;
  now?: () => number;
}

const WS_OPEN = 1;
const WS_POLICY_VIOLATION = 1008;
const MAX_MESSAGES = 100;
const MAX_SEEN_KEYS = 500;

export function computeBackoffDelay(
  attempt: number,
  baseDelayMs = 1000,
  maxDelayMs = 30000,
  jitterMs = 0
): number {
  const exp = Math.min(maxDelayMs, baseDelayMs * 2 ** Math.max(0, attempt));
  return exp + Math.max(0, jitterMs);
}

export function getMessageDedupKey(msg: WSMessage): string | null {
  const t = typeof msg.type === "string" ? msg.type : "";
  if (t === "pong" || t === "auth_ok" || t === "error") return null;

  const eventId = typeof msg.event_id === "string" && msg.event_id ? msg.event_id : null;
  const incidentId = typeof msg.incident_id === "string" && msg.incident_id ? msg.incident_id : null;
  const issueId = typeof msg.issue_id === "string" && msg.issue_id ? msg.issue_id : null;
  const recordId = typeof msg.id === "string" && msg.id ? msg.id : null;

  if (t === "new_event" && eventId) return `new_event:${eventId}`;
  if (t === "new_incident" && incidentId) return `new_incident:${incidentId}`;
  if ((t === "new_issue" || t === "issue_updated" || t === "issue_resolved" || t === "issue_reopened") && issueId) {
    return `${t}:${issueId}:${String(msg.status ?? "")}:${String(msg.observation_count ?? "")}`;
  }
  if (t === "notification" && recordId) return `notification:${recordId}`;
  if (eventId) return `${t || "event"}:${eventId}`;
  if (recordId) return `${t || "record"}:${recordId}`;
  return null;
}

export function createWSClientController(options: WSControllerOptions) {
  const baseDelayMs = options.baseDelayMs ?? 1000;
  const maxDelayMs = options.maxDelayMs ?? 30000;
  const heartbeatIntervalMs = options.heartbeatIntervalMs ?? 15000;
  const staleAfterMs = options.staleAfterMs ?? 45000;
  const pollIntervalMs = options.pollIntervalMs ?? 4000;
  const pollStartDelayMs = options.pollStartDelayMs ?? 3000;
  const nowFn = options.now ?? (() => Date.now());
  const jitterFn = options.jitterFn ?? (() => Math.floor(Math.random() * 300));

  let disposed = false;
  let socket: SocketLike | null = null;
  let heartbeatTimer: ReturnType<typeof setInterval> | null = null;
  let reconnectTimer: ReturnType<typeof setTimeout> | null = null;
  let pollStartTimer: ReturnType<typeof setTimeout> | null = null;
  let pollTimer: ReturnType<typeof setInterval> | null = null;
  let lastActivityAt = 0;
  let authRejectionLock = false;
  let networkOffline = false;

  const seenOrder: string[] = [];
  const seenSet = new Set<string>();

  const snapshot: WSControllerSnapshot = {
    messages: [],
    state: "offline",
    attempt: 0,
    messageSeq: 0,
    error: null,
  };

  const emit = () => {
    if (disposed) return;
    options.onSnapshot({
      ...snapshot,
      messages: [...snapshot.messages],
    });
  };

  const rememberKey = (key: string | null): boolean => {
    if (!key) return true;
    if (seenSet.has(key)) return false;
    seenSet.add(key);
    seenOrder.push(key);
    if (seenOrder.length > MAX_SEEN_KEYS) {
      const oldest = seenOrder.shift();
      if (oldest) seenSet.delete(oldest);
    }
    return true;
  };

  const pushMessage = (msg: WSMessage) => {
    if (disposed) return;
    if (!rememberKey(getMessageDedupKey(msg))) return;
    snapshot.messages = [msg, ...snapshot.messages].slice(0, MAX_MESSAGES);
    snapshot.messageSeq += 1;
    options.onMessage?.(msg);
    emit();
  };

  const clearHeartbeat = () => {
    if (heartbeatTimer !== null) {
      clearInterval(heartbeatTimer);
      heartbeatTimer = null;
    }
  };

  const clearReconnect = () => {
    if (reconnectTimer !== null) {
      clearTimeout(reconnectTimer);
      reconnectTimer = null;
    }
  };

  const clearPolling = () => {
    if (pollStartTimer !== null) {
      clearTimeout(pollStartTimer);
      pollStartTimer = null;
    }
    if (pollTimer !== null) {
      clearInterval(pollTimer);
      pollTimer = null;
    }
  };

  const closeCurrentSocket = () => {
    clearHeartbeat();
    if (socket) {
      const closing = socket;
      socket = null;
      closing.onopen = null;
      closing.onmessage = null;
      closing.onerror = null;
      closing.onclose = null;
      try {
        closing.close();
      } catch {
        /* ignore close errors */
      }
    }
  };

  const getChannelPoller = (): (() => Promise<WSMessage[]>) | null => {
    const ch = options.channel;
    if (ch === "events" && options.pollers?.events) return options.pollers.events;
    if (ch === "buses" && options.pollers?.buses) return options.pollers.buses;
    if (ch === "notifications" && options.pollers?.notifications) return options.pollers.notifications;
    return null;
  };

  const startPollingFallback = () => {
    if (disposed || pollTimer !== null || networkOffline) return;
    const poller = getChannelPoller();
    if (!poller) return;
    pollTimer = setInterval(async () => {
      if (disposed || networkOffline) return;
      if (socket && socket.readyState === WS_OPEN && snapshot.state === "live") {
        return;
      }
      if (!options.getToken()) return;
      try {
        const items = await poller();
        if (disposed) return;
        for (const item of items) {
          pushMessage(item);
        }
      } catch {
        /* keep current disconnected/reconnecting state honestly */
      }
    }, pollIntervalMs);
  };

  const schedulePollStart = () => {
    if (disposed || pollStartTimer !== null || pollTimer !== null) return;
    if (!getChannelPoller()) return;
    pollStartTimer = setTimeout(() => {
      pollStartTimer = null;
      startPollingFallback();
    }, pollStartDelayMs);
  };

  const openSocket = () => {
    if (disposed || networkOffline || authRejectionLock) return;
    clearReconnect();
    const token = options.getToken();
    if (!token) {
      closeCurrentSocket();
      clearPolling();
      snapshot.state = "offline";
      snapshot.error = "Authentication required for real-time updates";
      emit();
      return;
    }

    closeCurrentSocket();
    const targetUrl = `${options.wsBase}/api/ws/${options.channel}`;
    const ws = options.createSocket(targetUrl);
    socket = ws;
    snapshot.state = "connecting";
    snapshot.error = null;
    emit();

    ws.onopen = () => {
      if (disposed || socket !== ws) return;
      lastActivityAt = nowFn();
      try {
        ws.send(JSON.stringify({ type: "auth", token }));
      } catch {
        try {
          ws.close();
        } catch {
          /* ignore */
        }
        return;
      }

      clearHeartbeat();
      heartbeatTimer = setInterval(() => {
        if (disposed || socket !== ws) return;
        const now = nowFn();
        if (now - lastActivityAt > staleAfterMs) {
          snapshot.error = "WebSocket heartbeat timeout (stale connection)";
          try {
            ws.close();
          } catch {
            /* ignore */
          }
          return;
        }
        try {
          ws.send(JSON.stringify({ type: "ping", t: now }));
        } catch {
          /* close handler triggers reconnect */
        }
      }, heartbeatIntervalMs);
    };

    ws.onmessage = (event) => {
      if (disposed || socket !== ws) return;
      lastActivityAt = nowFn();
      let data: WSMessage;
      try {
        data = JSON.parse(event.data) as WSMessage;
      } catch {
        return;
      }
      if (!data || typeof data !== "object") return;

      if (data.type === "auth_ok") {
        snapshot.state = "live";
        snapshot.attempt = 0;
        snapshot.error = null;
        clearPolling();
        emit();
        return;
      }

      if (data.type === "error") {
        snapshot.error = typeof data.detail === "string" ? data.detail : "WebSocket authentication error";
        if (snapshot.state === "connecting") {
          authRejectionLock = true;
          snapshot.state = "offline";
          closeCurrentSocket();
          clearPolling();
          emit();
        }
        return;
      }

      if (data.type === "pong") {
        if (snapshot.state === "connecting") {
          snapshot.state = "live";
          snapshot.attempt = 0;
          snapshot.error = null;
          emit();
        }
        return;
      }

      if (snapshot.state === "connecting") {
        snapshot.state = "live";
        snapshot.attempt = 0;
        snapshot.error = null;
        clearPolling();
      }
      pushMessage(data);
    };

    ws.onerror = () => {
      if (disposed || socket !== ws) return;
      snapshot.error = snapshot.error ?? "WebSocket connection error";
      try {
        ws.close();
      } catch {
        /* ignore */
      }
    };

    ws.onclose = (ev) => {
      if (disposed || socket !== ws) return;
      clearHeartbeat();
      socket = null;

      if (ev?.code === WS_POLICY_VIOLATION || authRejectionLock) {
        authRejectionLock = true;
        snapshot.state = "offline";
        snapshot.error = snapshot.error ?? "Unauthorized WebSocket connection";
        clearPolling();
        emit();
        return;
      }

      if (networkOffline || !options.getToken()) {
        snapshot.state = "offline";
        emit();
        return;
      }

      snapshot.state = "reconnecting";
      const delay = computeBackoffDelay(snapshot.attempt, baseDelayMs, maxDelayMs, jitterFn(snapshot.attempt));
      snapshot.attempt += 1;
      emit();
      schedulePollStart();

      clearReconnect();
      reconnectTimer = setTimeout(() => {
        reconnectTimer = null;
        if (!disposed) openSocket();
      }, delay);
    };
  };

  openSocket();

  return {
    handleAuthChanged() {
      if (disposed) return;
      authRejectionLock = false;
      snapshot.attempt = 0;
      if (!options.getToken()) {
        closeCurrentSocket();
        clearReconnect();
        clearPolling();
        snapshot.state = "offline";
        snapshot.error = "Authentication required for real-time updates";
        emit();
        return;
      }
      openSocket();
    },
    handleNetworkOnline() {
      if (disposed) return;
      networkOffline = false;
      if (!authRejectionLock && options.getToken()) {
        snapshot.attempt = 0;
        openSocket();
      }
    },
    handleNetworkOffline() {
      if (disposed) return;
      networkOffline = true;
      closeCurrentSocket();
      clearReconnect();
      clearPolling();
      snapshot.state = "offline";
      snapshot.error = "Browser network offline";
      emit();
    },
    getSnapshot(): WSControllerSnapshot {
      return { ...snapshot, messages: [...snapshot.messages] };
    },
    dispose() {
      if (disposed) return;
      disposed = true;
      clearReconnect();
      clearPolling();
      closeCurrentSocket();
    },
  };
}
