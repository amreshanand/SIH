import { safeHref, safeText, sanitizeColor } from "./sanitize";

export interface MinimalDomDocument {
  createElement(tagName: string): HTMLElement;
}

export interface StopPopupInput {
  name: string;
  lat: number;
  lon: number;
}

export interface EventPopupItem {
  event_id: string;
  event_type: string;
  confidence: number;
  severity: string;
  created_at: string;
}

export interface IssuePopupItem {
  id: string;
  issue_id: string;
  issue_type: string;
  status: string;
  severity: string;
  department?: string | null;
  observation_count: number;
  metadata_json?: Record<string, unknown> | null;
}

export interface BusPopupInput {
  bus_number: string;
  status: string;
  source?: string | null;
  latitude: number;
  longitude: number;
  speed?: number | null;
  heading?: number | null;
  last_updated?: string | null;
}

export interface ChunkTooltipInput {
  chunk_id: string;
  chainage: string;
  health_score: number;
  active_issues_count: number;
}

export interface ChunkPopupInput extends ChunkTooltipInput {
  chunk_name: string;
  ward: string;
  status: string;
  issue_types?: Record<string, number>;
  issues_preview?: Array<{
    issue_id: string;
    severity: string;
  }>;
}

export interface ChunkPopupHandlers {
  onDispatchChunk: (chunkId: string) => void;
  onViewChunkManifest: (chunkId: string) => void;
}

function el(
  doc: MinimalDomDocument,
  tag: string,
  styleText?: string,
  text?: string
): HTMLElement {
  const node = doc.createElement(tag);
  if (styleText && node.style) {
    node.style.cssText = styleText;
  }
  if (text !== undefined) {
    node.textContent = text;
  }
  return node;
}

function createLink(
  doc: MinimalDomDocument,
  href: string,
  text: string,
  styleText: string
): HTMLAnchorElement {
  const anchor = doc.createElement("a") as HTMLAnchorElement;
  anchor.setAttribute("href", safeHref(href));
  anchor.style.cssText = styleText;
  anchor.textContent = text;
  return anchor;
}

export function buildRouteTooltipElement(
  doc: MinimalDomDocument,
  label: string
): HTMLElement {
  return el(doc, "span", "font-family:system-ui;font-size:11px;font-weight:600", safeText(label, "Route"));
}

export function buildStopPopupElement(
  doc: MinimalDomDocument,
  stop: StopPopupInput,
  routeLabel: string
): HTMLElement {
  const root = el(doc, "div", "font-family:system-ui;min-width:140px");
  const title = el(doc, "div", "font-size:12px;color:#111;font-weight:700", safeText(stop.name, "Stop"));
  const route = el(doc, "div", "font-size:10px;color:#555", `Route: ${safeText(routeLabel, "N/A")}`);
  const coords = el(
    doc,
    "div",
    "font-size:10px;color:#888",
    `${Number(stop.lat).toFixed(4)}, ${Number(stop.lon).toFixed(4)}`
  );
  root.appendChild(title);
  root.appendChild(route);
  root.appendChild(coords);
  return root;
}

export function buildEventMarkerElement(
  doc: MinimalDomDocument,
  color: string,
  count: number
): HTMLElement {
  const safeColor = sanitizeColor(color, "#888888");
  const safeCount = Math.max(1, Math.trunc(Number(count) || 1));
  if (safeCount === 1) {
    return el(
      doc,
      "div",
      `width:14px;height:14px;border-radius:50%;background:${safeColor};border:2px solid white;box-shadow:0 1px 4px rgba(0,0,0,0.5);`
    );
  }
  return el(
    doc,
    "div",
    `width:22px;height:22px;border-radius:50%;background:${safeColor};border:2px solid white;box-shadow:0 1px 4px rgba(0,0,0,0.5);display:flex;align-items:center;justify-content:center;color:white;font-size:10px;font-weight:bold;`,
    String(safeCount)
  );
}

export function buildEventPopupElement(
  doc: MinimalDomDocument,
  items: EventPopupItem[]
): HTMLElement {
  const root = el(doc, "div", "min-width:200px");
  const count = items.length;
  const heading = el(
    doc,
    "b",
    "font-size:12px",
    count === 1 ? safeText(items[0]?.event_type, "Event") : `${count} events`
  );
  root.appendChild(heading);

  items.slice(0, 8).forEach((e) => {
    const row = el(doc, "div", "font-size:10px;border-top:1px solid #eee;padding-top:3px;margin-top:3px;");

    const line1 = el(doc, "div");
    line1.appendChild(el(doc, "b", undefined, safeText(e.event_type, "EVENT")));
    line1.appendChild(el(doc, "span", "color:#888;margin-left:4px", safeText(e.event_id, "")));
    row.appendChild(line1);

    const confPct = Number.isFinite(Number(e.confidence)) ? (Number(e.confidence) * 100).toFixed(0) : "0";
    const line2 = el(
      doc,
      "div",
      undefined,
      `Confidence: ${confPct}% · Severity: ${safeText(e.severity, "N/A")}`
    );
    row.appendChild(line2);

    const timestamp = e.created_at ? new Date(e.created_at).toLocaleString() : "N/A";
    row.appendChild(el(doc, "div", "color:#999", timestamp));
    root.appendChild(row);
  });

  if (items.length > 8) {
    root.appendChild(el(doc, "div", "font-size:10px;color:#888;margin-top:3px;", `… +${items.length - 8} more`));
  }

  return root;
}

export function buildIssueMarkerElement(
  doc: MinimalDomDocument,
  emoji: string,
  statusColor: string,
  sevColor: string,
  count: number
): HTMLElement {
  const safeCount = Math.max(1, Math.trunc(Number(count) || 1));
  const size = safeCount === 1 ? 26 : 30;
  const safeStatusColor = sanitizeColor(statusColor, "#888888");
  const safeSevColor = sanitizeColor(sevColor, "#888888");
  const fontSize = safeCount === 1 ? 14 : 12;

  const box = el(
    doc,
    "div",
    `position:relative;width:${size}px;height:${size}px;border-radius:6px;background:${safeSevColor}22;border:2.5px solid ${safeStatusColor};box-shadow:0 2px 6px rgba(0,0,0,0.45);display:flex;align-items:center;justify-content:center;font-size:${fontSize}px;`
  );
  box.appendChild(el(doc, "span", undefined, safeText(emoji, "📍")));
  if (safeCount > 1) {
    box.appendChild(
      el(
        doc,
        "div",
        "position:absolute;top:-6px;right:-6px;background:#ef4444;color:white;border-radius:50%;width:14px;height:14px;font-size:8px;font-weight:bold;display:flex;align-items:center;justify-content:center;border:1.5px solid white",
        String(safeCount)
      )
    );
  }
  return box;
}

export function buildIssuePopupElement(
  doc: MinimalDomDocument,
  items: IssuePopupItem[],
  statusColors: Record<string, string>,
  severityColors: Record<string, string>
): HTMLElement {
  const root = el(doc, "div", "min-width:220px;font-family:system-ui");
  const topItem = items[0];
  const count = items.length;
  const headingText =
    count === 1
      ? safeText(topItem?.issue_type, "ISSUE").replaceAll("_", " ")
      : `${count} issues at this spot`;
  root.appendChild(el(doc, "b", "font-size:12px", headingText));

  items.slice(0, 8).forEach((issue) => {
    const row = el(doc, "div", "font-size:10px;border-top:1px solid #eee;padding-top:4px;margin-top:4px;");

    const line1 = el(doc, "div");
    line1.appendChild(
      el(
        doc,
        "b",
        `color:${sanitizeColor(statusColors[issue.status], "#333333")}`,
        safeText(issue.status, "UNKNOWN")
      )
    );
    line1.appendChild(el(doc, "span", undefined, " — "));
    line1.appendChild(
      el(doc, "b", undefined, safeText(issue.issue_type, "ISSUE").replaceAll("_", " "))
    );
    row.appendChild(line1);

    const line2 = el(doc, "div");
    line2.appendChild(el(doc, "span", "color:#555", safeText(issue.issue_id, "")));
    line2.appendChild(
      el(doc, "span", undefined, ` · Dept: ${safeText(issue.department, "N/A")}`)
    );
    row.appendChild(line2);

    const line3 = el(doc, "div");
    line3.appendChild(el(doc, "span", undefined, "Severity: "));
    line3.appendChild(
      el(
        doc,
        "b",
        `color:${sanitizeColor(severityColors[issue.severity], "#333333")}`,
        safeText(issue.severity, "N/A")
      )
    );
    line3.appendChild(
      el(doc, "span", undefined, ` · Obs: ${Number(issue.observation_count) || 0}`)
    );
    row.appendChild(line3);

    const metaTitle = issue.metadata_json?.title;
    if (typeof metaTitle === "string" && metaTitle.trim().length > 0) {
      row.appendChild(el(doc, "div", "color:#888;font-style:italic", metaTitle));
    }

    const issueIdEncoded = encodeURIComponent(safeText(issue.id, ""));
    row.appendChild(
      createLink(
        doc,
        `/issues/${issueIdEncoded}`,
        "View Details →",
        "color:#3b82f6;font-weight:600"
      )
    );
    root.appendChild(row);
  });

  if (items.length > 8) {
    root.appendChild(el(doc, "div", "font-size:10px;color:#888;margin-top:3px;", `… +${items.length - 8} more`));
  }

  return root;
}

export function buildBusPopupElement(
  doc: MinimalDomDocument,
  bus: BusPopupInput
): HTMLElement {
  const isSimulated = bus.source === "SIMULATED";
  const isActive = bus.status === "ACTIVE";
  const speedLabel = bus.speed != null ? `${Number(bus.speed).toFixed(1)} km/h` : "N/A";
  const headingLabel = bus.heading != null ? `${Number(bus.heading).toFixed(0)}°` : "N/A";
  const timeLabel = bus.last_updated ? new Date(bus.last_updated).toLocaleTimeString() : "N/A";

  const root = el(doc, "div", "min-width:190px;font-family:system-ui");

  const header = el(doc, "div", "display:flex;align-items:center;justify-content:space-between;margin-bottom:4px;");
  header.appendChild(el(doc, "b", "font-size:13px;color:#111", safeText(bus.bus_number, "BUS")));
  header.appendChild(
    el(
      doc,
      "span",
      `font-size:9px;padding:2px 6px;border-radius:4px;background:${isActive ? "#22c55e20" : "#ef444420"};color:${isActive ? "#16a34a" : "#dc2626"};font-weight:600`,
      safeText(bus.status, "UNKNOWN")
    )
  );
  root.appendChild(header);

  const body = el(doc, "div", "font-size:10px;color:#555;line-height:1.6");

  const gpsLine = el(doc, "div");
  gpsLine.appendChild(el(doc, "b", undefined, "GPS: "));
  gpsLine.appendChild(
    el(doc, "span", undefined, `${Number(bus.latitude).toFixed(4)}, ${Number(bus.longitude).toFixed(4)}`)
  );
  body.appendChild(gpsLine);

  const velLine = el(doc, "div");
  velLine.appendChild(el(doc, "b", undefined, "Speed: "));
  velLine.appendChild(el(doc, "span", undefined, `${speedLabel} | `));
  velLine.appendChild(el(doc, "b", undefined, "Heading: "));
  velLine.appendChild(el(doc, "span", undefined, headingLabel));
  body.appendChild(velLine);

  const timeLine = el(doc, "div");
  timeLine.appendChild(el(doc, "b", undefined, "Last Update: "));
  timeLine.appendChild(el(doc, "span", undefined, timeLabel));
  body.appendChild(timeLine);

  const srcLine = el(doc, "div", "margin-top:4px;padding-top:4px;border-top:1px solid #eee");
  srcLine.appendChild(el(doc, "b", undefined, "Source: "));
  srcLine.appendChild(
    el(
      doc,
      "span",
      `color:${isSimulated ? "#d97706" : "#2563eb"};font-weight:600`,
      safeText(bus.source, "N/A")
    )
  );
  body.appendChild(srcLine);

  root.appendChild(body);
  return root;
}

export function buildChunkTooltipElement(
  doc: MinimalDomDocument,
  chunk: ChunkTooltipInput,
  color: string
): HTMLElement {
  const safeColor = sanitizeColor(color, "#10b981");
  const root = el(doc, "div", "font-family:system-ui");

  const line1 = el(doc, "div");
  line1.appendChild(el(doc, "b", undefined, safeText(chunk.chunk_id, "")));
  line1.appendChild(el(doc, "span", undefined, ` · ${safeText(chunk.chainage, "")}`));
  root.appendChild(line1);

  const line2 = el(doc, "div");
  line2.appendChild(
    el(doc, "span", `color:${safeColor};font-weight:bold`, `PCI Health: ${Number(chunk.health_score) || 0}/100`)
  );
  line2.appendChild(
    el(doc, "span", undefined, ` · ${Math.max(0, Number(chunk.active_issues_count) || 0)} defects`)
  );
  root.appendChild(line2);

  return root;
}

export function buildChunkMarkerElement(
  doc: MinimalDomDocument,
  color: string,
  activeIssuesCount: number
): HTMLElement {
  const safeColor = sanitizeColor(color, "#10b981");
  const count = Math.max(0, Math.trunc(Number(activeIssuesCount) || 0));
  const pill = el(
    doc,
    "div",
    `background:${safeColor};color:white;border:2px solid white;border-radius:12px;padding:2px 6px;font-size:10px;font-weight:800;font-family:system-ui;box-shadow:0 2px 5px rgba(0,0,0,0.4);display:flex;align-items:center;gap:3px;white-space:nowrap;cursor:pointer`
  );
  pill.appendChild(el(doc, "span", undefined, "⚠️"));
  pill.appendChild(el(doc, "span", undefined, String(count)));
  return pill;
}

export function buildChunkPopupElement(
  doc: MinimalDomDocument,
  chunk: ChunkPopupInput,
  color: string,
  severityColors: Record<string, string>,
  handlers: ChunkPopupHandlers
): HTMLElement {
  const safeColor = sanitizeColor(color, "#10b981");
  const healthScore = Math.max(0, Math.min(100, Number(chunk.health_score) || 0));
  const activeCount = Math.max(0, Math.trunc(Number(chunk.active_issues_count) || 0));

  const root = el(doc, "div", "min-width:240px;font-family:system-ui;padding:2px");

  const header = el(doc, "div", "display:flex;justify-content:space-between;align-items:center;margin-bottom:4px;");
  header.appendChild(el(doc, "b", "font-size:13px;color:#0f172a;font-family:monospace", safeText(chunk.chunk_id, "")));
  header.appendChild(
    el(
      doc,
      "span",
      `font-size:9px;font-weight:bold;padding:2px 6px;border-radius:9999px;background:${safeColor}20;color:${safeColor};border:1px solid ${safeColor}`,
      `${safeText(chunk.status, "UNKNOWN")} · PCI ${healthScore}`
    )
  );
  root.appendChild(header);

  root.appendChild(el(doc, "div", "font-size:11px;font-weight:600;color:#334155;margin-bottom:2px", safeText(chunk.chunk_name, "")));

  const metaLine = el(doc, "div", "font-size:10px;color:#64748b;margin-bottom:6px");
  metaLine.appendChild(el(doc, "span", undefined, "Chainage: "));
  metaLine.appendChild(el(doc, "b", undefined, safeText(chunk.chainage, "")));
  metaLine.appendChild(el(doc, "span", undefined, ` (500m segment) · Ward: ${safeText(chunk.ward, "N/A")}`));
  root.appendChild(metaLine);

  const barCard = el(doc, "div", "margin-bottom:6px;background:#f8fafc;padding:5px;border-radius:6px;border:1px solid #e2e8f0;");
  const barLabelRow = el(doc, "div", "display:flex;justify-content:space-between;font-size:10px;margin-bottom:2px");
  barLabelRow.appendChild(el(doc, "span", "color:#64748b", "Pavement Condition:"));
  barLabelRow.appendChild(el(doc, "b", `color:${safeColor}`, `${healthScore}/100`));
  barCard.appendChild(barLabelRow);
  const barTrack = el(doc, "div", "height:5px;width:100%;background:#e2e8f0;border-radius:3px;overflow:hidden");
  barTrack.appendChild(el(doc, "div", `height:100%;width:${healthScore}%;background:${safeColor}`));
  barCard.appendChild(barTrack);
  root.appendChild(barCard);

  const summaryLine = el(doc, "div", "font-size:10px;color:#475569;margin-bottom:4px");
  summaryLine.appendChild(el(doc, "b", undefined, String(activeCount)));
  summaryLine.appendChild(el(doc, "span", undefined, " active defects detected in this 500m segment"));
  root.appendChild(summaryLine);

  const entries = Object.entries(chunk.issue_types || {});
  if (entries.length > 0) {
    const badgesWrap = el(doc, "div", "display:flex;flex-wrap:wrap;gap:3px;margin-bottom:6px");
    entries.forEach(([type, cnt]) => {
      badgesWrap.appendChild(
        el(
          doc,
          "span",
          "font-size:9px;background:#f1f5f9;color:#334155;padding:2px 5px;border-radius:4px;border:1px solid #cbd5e1;font-weight:600",
          `${type.replace(/_/g, " ")}: ${Number(cnt) || 0}`
        )
      );
    });
    root.appendChild(badgesWrap);
  }

  const previewItems = (chunk.issues_preview || []).slice(0, 4);
  if (previewItems.length > 0) {
    const previewWrap = el(doc, "div", "margin-bottom:8px");
    previewItems.forEach((iss) => {
      const itemRow = el(
        doc,
        "div",
        "font-size:10px;padding:3px 0;border-top:1px solid #f1f5f9;display:flex;justify-content:space-between;align-items:center;"
      );
      itemRow.appendChild(el(doc, "span", "font-weight:600;color:#1e293b", safeText(iss.issue_id, "")));
      itemRow.appendChild(
        el(
          doc,
          "span",
          `color:${sanitizeColor(severityColors[iss.severity], "#64748b")};font-weight:bold;font-size:9px;`,
          safeText(iss.severity, "")
        )
      );
      previewWrap.appendChild(itemRow);
    });
    root.appendChild(previewWrap);
  }

  const actions = el(doc, "div", "display:flex;flex-direction:column;gap:4px;margin-top:6px;");
  actions.appendChild(
    createLink(
      doc,
      `/issues?chunk=${encodeURIComponent(safeText(chunk.chunk_id, ""))}`,
      "Filter All Issues in This Chunk →",
      "display:block;text-align:center;background:#2563eb;color:white;text-decoration:none;font-size:10px;font-weight:bold;padding:5px 8px;border-radius:5px"
    )
  );

  if (activeCount > 0) {
    const dispatchBtn = doc.createElement("button") as HTMLButtonElement;
    dispatchBtn.type = "button";
    dispatchBtn.style.cssText =
      "background:#059669;color:white;border:none;font-size:10px;font-weight:bold;padding:5px 8px;border-radius:5px;cursor:pointer";
    dispatchBtn.textContent = "⚡ Dispatch Remediation Work Order";
    dispatchBtn.addEventListener("click", () => handlers.onDispatchChunk(chunk.chunk_id));
    actions.appendChild(dispatchBtn);
  }

  const manifestBtn = doc.createElement("button") as HTMLButtonElement;
  manifestBtn.type = "button";
  manifestBtn.style.cssText =
    "background:#475569;color:white;border:none;font-size:10px;font-weight:bold;padding:5px 8px;border-radius:5px;cursor:pointer";
  manifestBtn.textContent = "📋 Engineering Pavement Manifest";
  manifestBtn.addEventListener("click", () => handlers.onViewChunkManifest(chunk.chunk_id));
  actions.appendChild(manifestBtn);

  root.appendChild(actions);
  return root;
}
