"use client";

import { useEffect, useState, useRef } from "react";
import Link from "next/link";
import { api, getEvidenceImageUrl } from "@/lib/api";
import {
  createLiveFeedSubscription,
  INITIAL_LIVE_FEED_STATE,
  LiveFeedState,
} from "@/lib/liveFeedController";
import { safeHref } from "@/lib/sanitize";
import { useWebSocket, WSState } from "@/hooks/useWebSocket";
import { Card, CardHeader, Badge } from "@/components/ui/Card";
import { Event, Issue } from "@/types";

type VideoSource = "pothole_road" | "long_dashcam" | "cabin_view" | "highway" | "inspection";

const VIDEO_FEEDS: Record<VideoSource, { name: string; url: string; description: string }> = {
  pothole_road: {
    name: "CAM-01: Front Road Defect Sample (RAD)",
    url: "/videos/rad_pothole_dashcam.mp4",
    description: "Reference RAD (Road Anomaly Detection) dashcam clip for operator visual comparison",
  },
  long_dashcam: {
    name: "CAM-02: Transit Bus Moving POV Sample",
    url: "/videos/bad_road_15min.mp4",
    description: "Recorded bus driver dashcam POV on Indian roadways",
  },
  cabin_view: {
    name: "CAM-03: Bus Windshield Dashcam Sample",
    url: "/videos/bus_cabin_view.mp4",
    description: "Recorded windshield dashcam perspective along urban corridors",
  },
  highway: {
    name: "CAM-04: Transit BRT Corridor Sample",
    url: "/videos/highway_corridor.mp4",
    description: "Recorded urban transit corridor footage",
  },
  inspection: {
    name: "CAM-05: Pavement Distress Survey Sample",
    url: "/videos/road_pothole_inspection.mp4",
    description: "Recorded pavement distress and pothole survey footage",
  },
};

interface SimulatedPreviewItem {
  id: string;
  event_id: string;
  event_type: string;
  severity: string;
  confidence: number;
  location_name: string;
  created_at: string;
}

const LOCAL_PREVIEW_SAMPLES: Array<{
  event_type: string;
  severity: string;
  confidence: number;
  location_name: string;
}> = [
  { event_type: "POTHOLE", severity: "HIGH", confidence: 0.88, location_name: "FC Road BRT Corridor (Local Preview)" },
  { event_type: "WATERLOGGING", severity: "MEDIUM", confidence: 0.82, location_name: "JM Road Underpass (Local Preview)" },
  { event_type: "CRACK", severity: "LOW", confidence: 0.76, location_name: "Karve Road Stretch (Local Preview)" },
];

function deriveWorkflowStep(status?: string): "DETECTED" | "ASSIGNED" | "IN_PROGRESS" | "VERIFICATION" {
  switch (status) {
    case "ASSIGNED":
      return "ASSIGNED";
    case "IN_PROGRESS":
      return "IN_PROGRESS";
    case "PENDING_VERIFICATION":
    case "RESOLVED":
      return "VERIFICATION";
    default:
      return "DETECTED";
  }
}

function getWsBadgeProps(wsState: WSState): { label: string; variant: "success" | "warning" | "danger" | "default"; dotClass: string } {
  switch (wsState) {
    case "live":
      return { label: "WS LIVE", variant: "success", dotClass: "bg-emerald-500 animate-pulse" };
    case "connecting":
      return { label: "WS CONNECTING", variant: "warning", dotClass: "bg-amber-500 animate-pulse" };
    case "reconnecting":
      return { label: "WS RECONNECTING", variant: "warning", dotClass: "bg-amber-500 animate-pulse" };
    default:
      return { label: "WS DISCONNECTED", variant: "danger", dotClass: "bg-red-500" };
  }
}

function getEventEvidenceImages(evt: Event | null, issue: Issue | null): string[] {
  const candidates: string[] = [];
  const metaImgs = evt?.metadata_json?.images;
  if (Array.isArray(metaImgs)) {
    metaImgs.forEach((item) => {
      if (typeof item === "string" && item.trim()) {
        candidates.push(getEvidenceImageUrl(item));
      }
    });
  }
  if (evt?.evidence_url) {
    candidates.push(getEvidenceImageUrl(evt.evidence_url));
  }
  if (issue?.evidence_urls && Array.isArray(issue.evidence_urls)) {
    issue.evidence_urls.forEach((url) => {
      if (typeof url === "string" && url.trim()) {
        candidates.push(getEvidenceImageUrl(url));
      }
    });
  }
  return Array.from(new Set(candidates)).filter((url) => safeHref(url, "") !== "");
}

export default function LivePage() {
  const [feedState, setFeedState] = useState<LiveFeedState>(INITIAL_LIVE_FEED_STATE);
  const [activeVideo, setActiveVideo] = useState<VideoSource>("pothole_road");
  const [isPlaying, setIsPlaying] = useState(true);
  const [isMuted, setIsMuted] = useState(true);
  const [selectedImage, setSelectedImage] = useState<string | null>(null);
  const [updatingIssue, setUpdatingIssue] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);

  // Explicit opt-in client-side simulation preview — OFF by default and strictly isolated from real backend data
  const [simPreviewEnabled, setSimPreviewEnabled] = useState(false);
  const [simPreviewEvents, setSimPreviewEvents] = useState<SimulatedPreviewItem[]>([]);
  const simCounterRef = useRef(0);

  const videoRef = useRef<HTMLVideoElement | null>(null);
  const subscriptionRef = useRef<ReturnType<typeof createLiveFeedSubscription> | null>(null);

  const { state: wsState, connected } = useWebSocket("events", (latest) => {
    void subscriptionRef.current?.handleWebSocketMessage(latest);
  });

  useEffect(() => {
    const sub = createLiveFeedSubscription({
      client: api,
      onStateChange: setFeedState,
      pollIntervalMs: 5000,
    });
    subscriptionRef.current = sub;
    return () => {
      sub.dispose();
      subscriptionRef.current = null;
    };
  }, []);

  // Optional local UI simulation preview timer — NEVER sends requests to backend APIs
  useEffect(() => {
    if (!simPreviewEnabled) {
      return;
    }
    const pushPreviewSample = () => {
      const sample = LOCAL_PREVIEW_SAMPLES[simCounterRef.current % LOCAL_PREVIEW_SAMPLES.length];
      simCounterRef.current += 1;
      const item: SimulatedPreviewItem = {
        id: `sim-preview-${simCounterRef.current}`,
        event_id: `SIM-LOCAL-${String(simCounterRef.current).padStart(4, "0")}`,
        event_type: sample.event_type,
        severity: sample.severity,
        confidence: sample.confidence,
        location_name: sample.location_name,
        created_at: new Date().toISOString(),
      };
      setSimPreviewEvents((prev) => [item, ...prev.slice(0, 9)]);
    };

    const timer = setInterval(pushPreviewSample, 4000);
    return () => clearInterval(timer);
  }, [simPreviewEnabled]);

  useEffect(() => {
    if (!videoRef.current) return;
    videoRef.current.muted = isMuted;
    const playPromise = videoRef.current.play();
    if (playPromise !== undefined) {
      playPromise
        .then(() => setIsPlaying(true))
        .catch(() => setIsPlaying(false));
    }
  }, [activeVideo, isMuted]);

  const togglePlay = () => {
    if (!videoRef.current) return;
    if (videoRef.current.paused) {
      videoRef.current.play().then(() => setIsPlaying(true)).catch(() => {});
    } else {
      videoRef.current.pause();
      setIsPlaying(false);
    }
  };

  const toggleMute = () => {
    if (!videoRef.current) return;
    const nextMuted = !isMuted;
    videoRef.current.muted = nextMuted;
    setIsMuted(nextMuted);
  };

  const latestEvent = feedState.events[0] ?? null;
  const activeIssue = feedState.activeIssue;
  const workOrderStep = deriveWorkflowStep(activeIssue?.status);
  const evidenceImages = getEventEvidenceImages(latestEvent, activeIssue);
  const wsBadge = getWsBadgeProps(wsState);
  const streamStatus = feedState.streamStatus;
  const streamCamera = streamStatus?.cameras?.[0];
  const streamFps = streamCamera?.fps ?? streamStatus?.fps;

  const handleDispatchAuthority = async () => {
    if (!activeIssue) return;
    setUpdatingIssue(true);
    setActionError(null);
    try {
      await api.updateIssue(activeIssue.id, {
        status: "ASSIGNED",
        department: activeIssue.department || "ROAD_MAINTENANCE",
      });
      const updated = await api.getIssue(activeIssue.id);
      setFeedState((prev) => ({ ...prev, activeIssue: updated }));
    } catch (err: unknown) {
      setActionError(
        err instanceof Error ? err.message : "Failed to dispatch work order to authority"
      );
    } finally {
      setUpdatingIssue(false);
    }
  };

  const handleMarkInProgress = async () => {
    if (!activeIssue) return;
    setUpdatingIssue(true);
    setActionError(null);
    try {
      await api.updateIssue(activeIssue.id, { status: "IN_PROGRESS" });
      const updated = await api.getIssue(activeIssue.id);
      setFeedState((prev) => ({ ...prev, activeIssue: updated }));
    } catch (err: unknown) {
      setActionError(
        err instanceof Error ? err.message : "Failed to update work order status"
      );
    } finally {
      setUpdatingIssue(false);
    }
  };

  const activeRoadLabel =
    activeIssue?.affected_road ||
    (typeof latestEvent?.metadata_json?.road_name === "string"
      ? latestEvent.metadata_json.road_name
      : null) ||
    (latestEvent
      ? `${latestEvent.latitude.toFixed(4)}°N, ${latestEvent.longitude.toFixed(4)}°E`
      : "No active Edge detection location");

  return (
    <div className="p-6 space-y-6 max-w-[1600px] mx-auto">
      {/* Page Header */}
      <div className="flex items-center justify-between flex-wrap gap-4 pb-4 border-b border-slate-200">
        <div>
          <div className="flex items-center gap-2 mb-1 flex-wrap">
            <span className="text-xs font-semibold uppercase tracking-wider text-slate-500 font-mono">
              Live Backend Event Stream &amp; Dashcam Feed
            </span>
            <Badge text={wsBadge.label} variant={wsBadge.variant} />
            <Badge
              text={streamStatus?.running ? "BACKEND STREAM RUNNING" : "EDGE PASSIVE / STANDBY"}
              variant={streamStatus?.running ? "success" : "default"}
            />
          </div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">
            Live Urban Sensing Feed
          </h1>
          <p className="text-xs text-slate-600 mt-1 font-mono">
            Displays real backend Edge events &amp; issues &bull; Reference dashcam clip viewer &bull; Authoritative work order progression
          </p>
        </div>

        {/* Status & Explicit Preview Toggle Controls */}
        <div className="flex items-center gap-3 flex-wrap">
          <div className="flex items-center gap-2 bg-white border border-slate-200 px-3 py-1.5 rounded-lg text-xs font-mono shadow-xs">
            <span className={`w-2 h-2 rounded-full ${wsBadge.dotClass}`} />
            <span className="font-semibold text-slate-800">
              {connected ? "WebSocket Connected" : `Socket: ${wsState}`}
            </span>
          </div>

          <button
            type="button"
            onClick={() => void subscriptionRef.current?.refreshNow()}
            className="px-3 py-1.5 bg-white hover:bg-slate-50 border border-slate-200 text-slate-700 rounded-lg font-semibold text-xs transition-colors shadow-xs cursor-pointer"
          >
            Refresh Backend Feed
          </button>

          <button
            type="button"
            onClick={() => {
              setSimPreviewEnabled((prev) => {
                const next = !prev;
                if (!next) {
                  setSimPreviewEvents([]);
                }
                return next;
              });
            }}
            className={`px-3 py-1.5 rounded-lg font-semibold text-xs border transition-colors cursor-pointer ${
              simPreviewEnabled
                ? "bg-amber-100 border-amber-400 text-amber-900"
                : "bg-slate-100 border-slate-200 text-slate-700 hover:bg-slate-200"
            }`}
          >
            {simPreviewEnabled ? "Stop Local Simulation Preview" : "Open Local Simulation Preview"}
          </button>
        </div>
      </div>

      {/* Honest Error / Disconnected Alerts */}
      {(feedState.eventsError || feedState.streamError || actionError) && (
        <div
          role="alert"
          className="p-4 bg-red-50 border border-red-200 border-l-4 border-l-red-500 rounded-xl text-xs text-red-900 space-y-1"
        >
          <div className="font-bold font-mono uppercase">Backend Connection / Action Error</div>
          {feedState.eventsError && <p>Events feed error: {feedState.eventsError}</p>}
          {feedState.streamError && <p>Stream status error: {feedState.streamError}</p>}
          {actionError && <p>Work order update failed: {actionError}</p>}
        </div>
      )}

      {/* Disconnected WebSocket Notice */}
      {!connected && !feedState.loading && (
        <div className="p-3 bg-amber-50 border border-amber-200 rounded-xl text-xs text-amber-900 font-mono flex items-center justify-between flex-wrap gap-2">
          <span>
            Live WebSocket state is <b>{wsState}</b>. Displaying polled backend records only (synthetic client events are disabled).
          </span>
          {feedState.lastSyncedAt && (
            <span className="text-amber-700">
              Last backend sync: {new Date(feedState.lastSyncedAt).toLocaleTimeString()}
            </span>
          )}
        </div>
      )}

      {/* Reference Video Source Tabs */}
      <div className="flex items-center justify-between flex-wrap gap-3 border-b border-slate-200 pb-3">
        <div className="flex items-center gap-2 flex-wrap">
          <span className="text-xs font-semibold text-slate-700 uppercase tracking-wider mr-1 font-mono">
            REFERENCE DASHCAM CLIP:
          </span>
          {(Object.keys(VIDEO_FEEDS) as VideoSource[]).map((key) => {
            const feed = VIDEO_FEEDS[key];
            const isSel = activeVideo === key;
            return (
              <button
                key={key}
                type="button"
                onClick={() => setActiveVideo(key)}
                className={`px-3 py-1.5 rounded-lg text-xs font-medium transition-all cursor-pointer shadow-xs ${
                  isSel
                    ? "bg-blue-600 text-white font-semibold ring-2 ring-blue-600/30"
                    : "bg-white border border-slate-200 text-slate-700 hover:bg-slate-50 hover:text-slate-900"
                }`}
              >
                {feed.name}
              </button>
            );
          })}
        </div>
        <span className="text-[11px] font-mono text-slate-500">
          Pre-recorded sample footage for visual reference
        </span>
      </div>

      {/* Main Sensing Grid: Video Feed & Real Backend Telemetry */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <div className="lg:col-span-2">
          <div className="rounded-xl overflow-hidden bg-slate-950 border border-slate-800 shadow-md">
            <div className="bg-slate-900 border-b border-slate-800 py-2.5 px-4 text-white flex items-center justify-between flex-wrap gap-2">
              <div className="flex items-center gap-2.5">
                <span className={`w-2.5 h-2.5 rounded-full ${streamStatus?.running ? "bg-emerald-500 animate-pulse" : "bg-slate-500"}`} />
                <span className="text-xs font-bold font-mono tracking-wide text-slate-100">
                  {VIDEO_FEEDS[activeVideo].name}
                </span>
                <Badge text="REFERENCE CLIP" variant="info" />
              </div>
              <div className="text-xs font-mono text-slate-400">
                LATEST LOCATION: <span className="text-white font-semibold">{activeRoadLabel}</span>
              </div>
            </div>

            <div className="relative aspect-video bg-black flex items-center justify-center overflow-hidden">
              <video
                ref={videoRef}
                key={activeVideo}
                src={VIDEO_FEEDS[activeVideo].url}
                autoPlay
                loop
                muted={isMuted}
                playsInline
                onPlay={() => setIsPlaying(true)}
                onPause={() => setIsPlaying(false)}
                className="w-full h-full object-cover"
              />

              {/* Top-Right Telemetry HUD (Strictly from Backend State) */}
              <div className="absolute top-3 right-3 bg-slate-900/90 border border-slate-700 px-3 py-2 rounded text-[11px] text-right text-white space-y-0.5 shadow-xl pointer-events-none font-mono backdrop-blur-sm">
                <div className="text-cyan-300 font-bold">
                  AI MODE: {streamStatus?.ai_mode || "STANDBY / UNVERIFIED"}
                </div>
                <div className="text-slate-200">
                  BACKEND STREAM: {streamStatus?.running ? "RUNNING" : "IDLE"}
                </div>
                <div className="text-slate-300">
                  FPS: {streamFps != null ? `${streamFps.toFixed(1)} FPS` : "N/A"}
                </div>
                <div className="text-amber-300">
                  {latestEvent
                    ? `LAST EVENT: ${latestEvent.event_type} (${Math.round(latestEvent.confidence * 100)}%)`
                    : "NO BACKEND DETECTIONS YET"}
                </div>
              </div>

              {/* Bottom Playback Controls */}
              <div className="absolute bottom-3 left-3 right-3 flex items-center justify-between gap-2 pointer-events-auto">
                <div className="flex items-center gap-2 bg-slate-950/80 border border-slate-700/80 backdrop-blur-sm px-3 py-1.5 rounded-lg shadow-lg">
                  <button
                    type="button"
                    onClick={togglePlay}
                    className="text-xs font-semibold text-white hover:text-cyan-400 flex items-center gap-1 cursor-pointer transition-colors"
                  >
                    <span>{isPlaying ? "⏸ Pause" : "▶ Play"}</span>
                  </button>
                  <span className="text-slate-600">|</span>
                  <button
                    type="button"
                    onClick={toggleMute}
                    className="text-xs font-semibold text-slate-300 hover:text-white flex items-center gap-1 cursor-pointer transition-colors"
                  >
                    <span>{isMuted ? "🔇 Unmute" : "🔊 Audio On"}</span>
                  </button>
                </div>
                <span className="text-[11px] bg-slate-950/80 text-slate-300 border border-slate-700 px-2.5 py-1 rounded font-mono">
                  {VIDEO_FEEDS[activeVideo].description}
                </span>
              </div>
            </div>
          </div>
        </div>

        {/* Right Column: Live Backend Stream Telemetry */}
        <div className="space-y-4">
          <Card>
            <CardHeader>
              <span className="text-xs font-bold text-slate-800 uppercase tracking-wider font-mono">
                Backend Stream Telemetry
              </span>
              <Badge
                text={streamStatus?.running ? "ACTIVE" : "STANDBY"}
                variant={streamStatus?.running ? "success" : "default"}
              />
            </CardHeader>
            <div className="p-4 space-y-2.5 text-xs font-mono">
              <div className="flex justify-between py-1 border-b border-slate-100">
                <span className="text-slate-600">Edge Stream Bus ID</span>
                <span className="font-semibold text-slate-900">{streamStatus?.bus_id || "None attached"}</span>
              </div>
              <div className="flex justify-between py-1 border-b border-slate-100">
                <span className="text-slate-600">AI Inference Mode</span>
                <span className="font-semibold text-slate-900">{streamStatus?.ai_mode || "Unavailable"}</span>
              </div>
              <div className="flex justify-between py-1 border-b border-slate-100">
                <span className="text-slate-600">GPS Provider Mode</span>
                <span className="font-semibold text-slate-900">{streamStatus?.gps_mode || "Unavailable"}</span>
              </div>
              <div className="flex justify-between py-1 border-b border-slate-100">
                <span className="text-slate-600">Cameras Reported</span>
                <span className="font-semibold text-slate-900">{streamStatus?.cameras?.length ?? 0}</span>
              </div>
              <div className="flex justify-between py-1 border-b border-slate-100">
                <span className="text-slate-600">Events Queued / Received</span>
                <span className="font-bold text-blue-700">{feedState.events.length} Records</span>
              </div>
              <div className="flex justify-between py-1">
                <span className="text-slate-600">Latest Detection Corridor</span>
                <span className="font-semibold text-slate-900 truncate max-w-[170px]" title={activeRoadLabel}>
                  {activeRoadLabel}
                </span>
              </div>
            </div>
          </Card>

          <Card>
            <CardHeader>
              <span className="text-xs font-bold text-slate-800 uppercase tracking-wider font-mono">
                Latest Evidence Capture
              </span>
              <Badge text={`${evidenceImages.length} ATTACHED`} variant={evidenceImages.length > 0 ? "success" : "default"} />
            </CardHeader>
            <div className="p-4 text-xs text-slate-600 space-y-2 font-sans">
              {evidenceImages.length > 0 ? (
                <div className="grid grid-cols-3 gap-2">
                  {evidenceImages.slice(0, 3).map((url, idx) => (
                    <button
                      key={url}
                      type="button"
                      onClick={() => setSelectedImage(url)}
                      className="aspect-video rounded overflow-hidden border border-slate-200 hover:border-blue-500 cursor-pointer"
                    >
                      <img src={url} alt={`Evidence ${idx + 1}`} className="w-full h-full object-cover" />
                    </button>
                  ))}
                </div>
              ) : (
                <p className="text-slate-500 font-mono text-[11px]">
                  No real evidence images attached to the latest backend event yet.
                </p>
              )}
            </div>
          </Card>
        </div>
      </div>

      {/* Authoritative Latest Issue Workflow (Only Shown When Backend Issue Exists) */}
      <Card>
        <CardHeader>
          <div className="flex items-center justify-between w-full flex-wrap gap-2">
            <div>
              <span className="text-xs font-bold text-slate-800 uppercase tracking-wider font-mono">
                Latest Backend Issue &amp; Authority Workflow
              </span>
              <p className="text-[11px] text-slate-500 font-mono mt-0.5">
                {activeIssue
                  ? `${activeIssue.issue_id} · ${activeIssue.issue_type} · ${activeIssue.severity}`
                  : "Waiting for verified issue record from backend"}
              </p>
            </div>
            {activeIssue && (
              <div className="flex items-center gap-2">
                <Badge text={`STATUS: ${activeIssue.status}`} variant={activeIssue.status === "RESOLVED" ? "success" : "info"} />
                <Link
                  href={safeHref(`/issues/${encodeURIComponent(activeIssue.id)}`)}
                  className="text-xs px-3 py-1.5 bg-white hover:bg-slate-50 border border-slate-200 rounded-lg font-medium text-slate-700"
                >
                  Open Full Issue File →
                </Link>
              </div>
            )}
          </div>
        </CardHeader>
        <div className="p-4">
          {activeIssue ? (
            <div className="flex items-center justify-between flex-wrap gap-3 bg-slate-50 p-3.5 rounded-xl border border-slate-200">
              <div className="text-xs text-slate-700">
                <span className="font-semibold text-slate-900">Corridor:</span>{" "}
                {activeIssue.affected_road || `${activeIssue.latitude.toFixed(4)}, ${activeIssue.longitude.toFixed(4)}`}{" "}
                &bull; <span className="font-semibold">Observations:</span> {activeIssue.observation_count}
              </div>
              <div className="flex items-center gap-2">
                {workOrderStep === "DETECTED" && (
                  <button
                    type="button"
                    disabled={updatingIssue}
                    onClick={() => void handleDispatchAuthority()}
                    className="px-4 py-2 bg-blue-600 hover:bg-blue-700 disabled:opacity-50 text-white rounded-lg font-semibold text-xs cursor-pointer"
                  >
                    {updatingIssue ? "Assigning..." : "Assign to Road Authority"}
                  </button>
                )}
                {workOrderStep === "ASSIGNED" && (
                  <button
                    type="button"
                    disabled={updatingIssue}
                    onClick={() => void handleMarkInProgress()}
                    className="px-4 py-2 bg-amber-600 hover:bg-amber-700 disabled:opacity-50 text-white rounded-lg font-semibold text-xs cursor-pointer"
                  >
                    {updatingIssue ? "Updating..." : "Mark Repair In Progress"}
                  </button>
                )}
                {workOrderStep === "IN_PROGRESS" && (
                  <Link
                    href="/consensus"
                    className="px-4 py-2 bg-emerald-600 hover:bg-emerald-700 text-white rounded-lg font-semibold text-xs"
                  >
                    Proceed to Multi-Bus Verification →
                  </Link>
                )}
              </div>
            </div>
          ) : (
            <p className="text-xs text-slate-500 font-mono">
              No active backend issue selected. New confirmed Edge detections appear here automatically.
            </p>
          )}
        </div>
      </Card>

      {/* Real Backend Event Feed Table */}
      <Card>
        <CardHeader>
          <div className="flex items-center justify-between w-full">
            <div className="flex items-center gap-2.5">
              <span className={`w-2 h-2 rounded-full ${wsBadge.dotClass}`} />
              <span className="text-xs font-bold text-slate-800 uppercase tracking-wider font-mono">
                Live Edge Event Log (Backend Data Only)
              </span>
              <Badge text={`${feedState.events.length} Records`} variant="default" />
            </div>
          </div>
        </CardHeader>
        <div className="overflow-x-auto">
          {feedState.loading && feedState.events.length === 0 ? (
            <div className="p-8 text-center text-xs font-mono text-slate-500">
              Loading backend detection stream...
            </div>
          ) : feedState.events.length === 0 ? (
            <div className="p-8 text-center space-y-1">
              <p className="text-sm font-semibold text-slate-700">
                No live detection events received yet
              </p>
              <p className="text-xs text-slate-500 font-mono">
                Genuine Edge detections submitted via POST /api/events appear here in real time.
              </p>
            </div>
          ) : (
            <table className="w-full text-left text-xs border-collapse">
              <thead>
                <tr className="bg-slate-50 border-b border-slate-200 text-slate-700 uppercase text-[10px] tracking-wider font-mono font-semibold">
                  <th className="py-2.5 px-4">Timestamp</th>
                  <th className="py-2.5 px-4">Event ID</th>
                  <th className="py-2.5 px-4">Classification</th>
                  <th className="py-2.5 px-4">Coordinates</th>
                  <th className="py-2.5 px-4">Source</th>
                  <th className="py-2.5 px-4 text-right">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 font-mono text-[11px]">
                {feedState.events.slice(0, 15).map((evt) => (
                  <tr key={evt.id || evt.event_id} className="hover:bg-slate-50 transition-colors">
                    <td className="py-2.5 px-4 text-slate-500">
                      {evt.created_at ? new Date(evt.created_at).toLocaleTimeString() : "N/A"}
                    </td>
                    <td className="py-2.5 px-4 font-bold text-blue-600">{evt.event_id}</td>
                    <td className="py-2.5 px-4">
                      <span className="font-semibold text-slate-900">{evt.event_type}</span>{" "}
                      <span className="text-slate-500">
                        ({Math.round((evt.confidence || 0) * 100)}% · {evt.severity})
                      </span>
                    </td>
                    <td className="py-2.5 px-4 text-slate-700">
                      {evt.latitude.toFixed(4)}, {evt.longitude.toFixed(4)}
                    </td>
                    <td className="py-2.5 px-4 text-slate-600">{evt.source}</td>
                    <td className="py-2.5 px-4 text-right">
                      <span className="px-2.5 py-0.5 rounded-full text-[10px] font-bold bg-blue-50 text-blue-700 border border-blue-200">
                        {evt.status}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      </Card>

      {/* Isolated Explicit Local Simulation Preview (Zero DB / API Calls) */}
      {simPreviewEnabled && (
        <Card>
          <CardHeader>
            <div className="flex items-center justify-between w-full flex-wrap gap-2">
              <div className="flex items-center gap-2">
                <Badge text="SIMULATED PREVIEW — LOCAL ONLY" variant="warning" />
                <span className="text-xs font-bold text-amber-900 font-mono">
                  Isolated UI Sample Preview (Never Written to Backend Database)
                </span>
              </div>
              <span className="text-[11px] font-mono text-amber-800">
                {simPreviewEvents.length} preview rows
              </span>
            </div>
          </CardHeader>
          <div className="p-4 space-y-2 text-xs font-mono">
            {simPreviewEvents.length === 0 ? (
              <p className="text-amber-800">Generating next local preview row every 4 seconds (no API requests made)...</p>
            ) : (
              simPreviewEvents.map((row) => (
                <div key={row.id} className="flex items-center justify-between border-b border-amber-100 pb-1.5">
                  <span>
                    <b>{row.event_id}</b> · {row.event_type} ({Math.round(row.confidence * 100)}%)
                  </span>
                  <span className="text-slate-600">{row.location_name}</span>
                </div>
              ))
            )}
          </div>
        </Card>
      )}

      {/* Evidence Lightbox Modal */}
      {selectedImage && safeHref(selectedImage, "") !== "" && (
        <div
          className="fixed inset-0 z-50 bg-black/80 flex items-center justify-center p-4 backdrop-blur-sm"
          onClick={() => setSelectedImage(null)}
        >
          <div
            className="relative max-w-4xl w-full bg-slate-900 border border-slate-700 rounded-xl overflow-hidden shadow-2xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="p-3 bg-slate-800 border-b border-slate-700 flex items-center justify-between text-white text-xs">
              <span className="font-mono font-bold">EVIDENCE PREVIEW</span>
              <button
                type="button"
                onClick={() => setSelectedImage(null)}
                className="px-2 py-1 rounded bg-slate-700 hover:bg-slate-600 text-slate-200 font-bold"
              >
                ✕ CLOSE
              </button>
            </div>
            <div className="aspect-video bg-black flex items-center justify-center p-2">
              <img src={safeHref(selectedImage)} alt="Evidence Preview" className="max-h-full max-w-full object-contain rounded" />
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
