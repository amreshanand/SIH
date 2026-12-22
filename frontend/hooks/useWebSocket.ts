"use client";

import { useEffect, useRef, useState } from "react";
import { auth, WS_BASE } from "../lib/api";
import {
  createWSClientController,
  type SocketLike,
  type WSMessage,
  type WSState,
} from "../lib/wsClientController";

function createBrowserSocket(url: string): SocketLike {
  const ws = new WebSocket(url);
  const adapter: SocketLike = {
    get readyState() {
      return ws.readyState;
    },
    onopen: null,
    onmessage: null,
    onerror: null,
    onclose: null,
    send: (data: string) => ws.send(data),
    close: (code?: number) => ws.close(code),
  };
  ws.onopen = (ev) => adapter.onopen?.(ev);
  ws.onmessage = (ev) => {
    if (typeof ev.data === "string") {
      adapter.onmessage?.({ data: ev.data });
    }
  };
  ws.onerror = (ev) => adapter.onerror?.(ev);
  ws.onclose = (ev) => adapter.onclose?.({ code: ev.code, reason: ev.reason });
  return adapter;
}

export type { WSMessage, WSState };

export function useWebSocket(channel: string, onMessage?: (msg: WSMessage) => void) {
  const [messages, setMessages] = useState<WSMessage[]>([]);
  const [state, setState] = useState<WSState>("connecting");
  const [attempt, setAttempt] = useState(0);
  const [messageSeq, setMessageSeq] = useState(0);
  const [error, setError] = useState<string | null>(null);

  const onMessageRef = useRef(onMessage);

  useEffect(() => {
    onMessageRef.current = onMessage;
  }, [onMessage]);

  useEffect(() => {
    const controller = createWSClientController({
      channel,
      wsBase: WS_BASE,
      getToken: () => auth.token,
      createSocket: createBrowserSocket,
      onSnapshot: (snap) => {
        setMessages(snap.messages);
        setState(snap.state);
        setAttempt(snap.attempt);
        setMessageSeq(snap.messageSeq);
        setError(snap.error);
      },
      onMessage: (msg) => {
        onMessageRef.current?.(msg);
      },
      pollers: {
        events: async () => {
          const { api } = await import("../lib/api");
          const res = await api.getEvents({ limit: "20" });
          return ((res?.events ?? []) as unknown as WSMessage[]).map((e) => ({
            ...e,
            type: (e.type as string) || "event",
          }));
        },
        buses: async () => {
          const { api } = await import("../lib/api");
          const rows = await api.getBusLocations();
          return (rows ?? []).map((b) => ({
            type: "telemetry",
            id: `${b.bus_id}:${b.last_updated ?? ""}`,
            bus_id: b.bus_id,
            data: b,
          }));
        },
        notifications: async () => {
          const { api } = await import("../lib/api");
          const res = await api.getNotifications();
          return (res?.notifications ?? []).map((n) => ({
            type: "notification",
            id: n.id,
            title: n.title,
            body: n.body,
            notification_type: n.notification_type,
          }));
        },
      },
    });

    const onAuthChanged = () => controller.handleAuthChanged();
    const onOnline = () => controller.handleNetworkOnline();
    const onOffline = () => controller.handleNetworkOffline();

    window.addEventListener("auth-changed", onAuthChanged);
    window.addEventListener("online", onOnline);
    window.addEventListener("offline", onOffline);

    return () => {
      window.removeEventListener("auth-changed", onAuthChanged);
      window.removeEventListener("online", onOnline);
      window.removeEventListener("offline", onOffline);
      controller.dispose();
    };
  }, [channel]);

  return { messages, state, connected: state === "live", attempt, messageSeq, error };
}

