import type { Event, Issue, StreamStatus } from "../types";

export interface LiveFeedState {
  loading: boolean;
  events: Event[];
  activeIssue: Issue | null;
  streamStatus: StreamStatus | null;
  eventsError: string | null;
  streamError: string | null;
  lastSyncedAt: string | null;
}

export interface LiveFeedClient {
  getEvents(params?: Record<string, string>): Promise<{ events: Event[]; total: number }>;
  getIssues(params?: Record<string, string>): Promise<{ issues: Issue[]; total: number }>;
  getIssue(id: string): Promise<Issue>;
  getStreamStatus(): Promise<StreamStatus>;
}

export const INITIAL_LIVE_FEED_STATE: LiveFeedState = {
  loading: true,
  events: [],
  activeIssue: null,
  streamStatus: null,
  eventsError: null,
  streamError: null,
  lastSyncedAt: null,
};

/**
 * Pure controller managing real-time backend subscriptions and polling without
 * fabricating synthetic events on mount, timer ticks, or API failures.
 */
export function createLiveFeedSubscription(options: {
  client: LiveFeedClient;
  onStateChange: (updater: (prev: LiveFeedState) => LiveFeedState) => void;
  pollIntervalMs?: number;
  setIntervalFn?: typeof setInterval;
  clearIntervalFn?: typeof clearInterval;
}) {
  const {
    client,
    onStateChange,
    pollIntervalMs = 5000,
    setIntervalFn = setInterval,
    clearIntervalFn = clearInterval,
  } = options;

  let disposed = false;

  const refreshAll = async () => {
    const [eventsRes, issuesRes, streamRes] = await Promise.allSettled([
      client.getEvents({ limit: "15" }),
      client.getIssues({ limit: "5" }),
      client.getStreamStatus(),
    ]);

    if (disposed) return;

    onStateChange((prev) => {
      const next: LiveFeedState = {
        ...prev,
        loading: false,
      };

      if (eventsRes.status === "fulfilled") {
        next.events = Array.isArray(eventsRes.value?.events) ? eventsRes.value.events : [];
        next.eventsError = null;
        next.lastSyncedAt = new Date().toISOString();
      } else {
        const msg =
          eventsRes.reason instanceof Error
            ? eventsRes.reason.message
            : "Failed to load backend detection events";
        next.eventsError = msg;
      }

      if (issuesRes.status === "fulfilled") {
        const list = Array.isArray(issuesRes.value?.issues) ? issuesRes.value.issues : [];
        next.activeIssue = list[0] ?? null;
      }

      if (streamRes.status === "fulfilled") {
        next.streamStatus = streamRes.value;
        next.streamError = null;
      } else {
        const msg =
          streamRes.reason instanceof Error
            ? streamRes.reason.message
            : "Unable to reach edge stream status endpoint";
        next.streamError = msg;
      }

      return next;
    });
  };

  const handleWebSocketMessage = async (msg: Record<string, unknown>) => {
    if (disposed) return;
    const type = typeof msg.type === "string" ? msg.type : "";

    if (type === "new_event") {
      // Re-fetch authoritative backend events rather than trusting unverified client state
      await refreshAll();
      return;
    }

    if (type === "new_issue" || type === "issue_updated") {
      const issueId = typeof msg.issue_id === "string" ? msg.issue_id : null;
      if (!issueId) {
        await refreshAll();
        return;
      }
      try {
        const issue = await client.getIssue(issueId);
        if (disposed) return;
        onStateChange((prev) => ({
          ...prev,
          activeIssue: issue,
          lastSyncedAt: new Date().toISOString(),
        }));
      } catch {
        // Leave existing state intact; background polling will retry
      }
    }
  };

  void refreshAll();
  const pollTimer = setIntervalFn(() => {
    void refreshAll();
  }, pollIntervalMs);

  return {
    refreshNow: refreshAll,
    handleWebSocketMessage,
    dispose() {
      disposed = true;
      clearIntervalFn(pollTimer);
    },
  };
}
