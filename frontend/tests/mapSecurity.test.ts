import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { escapeHtml, safeHref, sanitizeColor } from "../lib/sanitize";
import {
  buildBusPopupElement,
  buildChunkMarkerElement,
  buildChunkPopupElement,
  buildChunkTooltipElement,
  buildEventMarkerElement,
  buildEventPopupElement,
  buildIssueMarkerElement,
  buildIssuePopupElement,
  buildRouteTooltipElement,
  buildStopPopupElement,
  type MinimalDomDocument,
} from "../lib/mapPopups";

class StubElement {
  tagName: string;
  children: StubElement[] = [];
  attributes: Record<string, string> = {};
  style: { cssText: string } = { cssText: "" };
  listeners: Record<string, Array<() => void>> = {};
  type = "";
  private _textContent = "";

  constructor(tagName: string) {
    this.tagName = tagName.toLowerCase();
  }

  get textContent(): string {
    return this._textContent + this.children.map((c) => c.textContent).join("");
  }

  set textContent(value: string) {
    this._textContent = String(value);
  }

  set innerHTML(_value: string) {
    throw new Error("innerHTML assignment is forbidden in safe Leaflet DOM builders");
  }

  appendChild(child: StubElement): StubElement {
    this.children.push(child);
    return child;
  }

  setAttribute(name: string, value: string): void {
    this.attributes[name] = String(value);
  }

  getAttribute(name: string): string | undefined {
    return this.attributes[name];
  }

  addEventListener(event: string, fn: () => void): void {
    this.listeners[event] ??= [];
    this.listeners[event].push(fn);
  }
}

function createStubDocument(): MinimalDomDocument {
  return {
    createElement(tagName: string) {
      return new StubElement(tagName) as unknown as HTMLElement;
    },
  };
}

function walkTree(node: StubElement, visitor: (el: StubElement) => void): void {
  visitor(node);
  for (const child of node.children) {
    walkTree(child, visitor);
  }
}

test("safeHref blocks javascript, data, vbscript, control-char obfuscation, and protocol-relative URLs", () => {
  const maliciousUrls = [
    "javascript:alert(1)",
    "  JaVaScRiPt:alert(1)",
    "java\tscript:alert(1)",
    "java\nscript:alert(1)",
    "data:text/html,<script>alert(1)</script>",
    "vbscript:msgbox(1)",
    "//attacker.example/phish",
    "\\\\attacker.example\\share",
    "",
  ];

  for (const url of maliciousUrls) {
    assert.equal(safeHref(url), "#", `Expected ${JSON.stringify(url)} to be neutralized`);
  }

  assert.equal(safeHref("/issues/123"), "/issues/123");
  assert.equal(safeHref("/issues?chunk=CHK-01"), "/issues?chunk=CHK-01");
  assert.equal(safeHref("https://example.org/evidence/1.jpg"), "https://example.org/evidence/1.jpg");
});

test("escapeHtml and sanitizeColor neutralize HTML/CSS injection vectors", () => {
  const escaped = escapeHtml(`<img src=x onerror="alert('xss')">`);
  assert.equal(escaped.includes("<"), false);
  assert.equal(escaped.includes(">"), false);
  assert.equal(escaped.includes("&lt;img"), true);

  assert.equal(sanitizeColor("#ef4444"), "#ef4444");
  assert.equal(sanitizeColor("red; background:url(javascript:alert(1))"), "#888888");
});

test("all Leaflet popup and tooltip builders keep malicious payloads inside textContent without HTML parsing or inline handlers", () => {
  const doc = createStubDocument();
  const xssScript = `<script>alert("xss")</script>`;
  const xssImg = `<img src=x onerror=alert(2)>`;
  const xssSvg = `"><svg onload=alert(3)>`;

  const routeTip = buildRouteTooltipElement(doc, `Route ${xssScript}`) as unknown as StubElement;
  const stopPopup = buildStopPopupElement(
    doc,
    { name: `Stop ${xssImg}`, lat: 18.53, lon: 73.84 },
    `Corridor ${xssSvg}`
  ) as unknown as StubElement;
  const eventPopup = buildEventPopupElement(doc, [
    {
      event_id: xssImg,
      event_type: xssScript,
      confidence: 0.87,
      severity: xssSvg,
      created_at: "2026-12-18T10:00:00Z",
    },
  ]) as unknown as StubElement;
  const issuePopup = buildIssuePopupElement(
    doc,
    [
      {
        id: `javascript:alert(4)/../bad${xssScript}`,
        issue_id: xssScript,
        issue_type: xssImg,
        status: `OPEN${xssSvg}`,
        severity: "CRITICAL",
        department: xssImg,
        observation_count: 3,
        metadata_json: { title: xssScript },
      },
    ],
    { OPEN: "red;bad:css" },
    { CRITICAL: "#ef4444" }
  ) as unknown as StubElement;
  const busPopup = buildBusPopupElement(doc, {
    bus_number: xssScript,
    status: "ACTIVE",
    source: xssImg,
    latitude: 18.52,
    longitude: 73.85,
  }) as unknown as StubElement;
  const chunkTooltip = buildChunkTooltipElement(
    doc,
    { chunk_id: xssSvg, chainage: xssImg, health_score: 45, active_issues_count: 2 },
    "#ef4444"
  ) as unknown as StubElement;

  let dispatchedId = "";
  let manifestId = "";
  const chunkPopup = buildChunkPopupElement(
    doc,
    {
      chunk_id: `CHK' onclick='alert(9)'`,
      chunk_name: xssScript,
      ward: xssImg,
      chainage: xssSvg,
      status: "POOR",
      health_score: 35,
      active_issues_count: 2,
      issue_types: { [xssScript]: 2 },
      issues_preview: [{ issue_id: xssImg, severity: "CRITICAL" }],
    },
    "#ef4444",
    { CRITICAL: "#ef4444" },
    {
      onDispatchChunk: (id) => {
        dispatchedId = id;
      },
      onViewChunkManifest: (id) => {
        manifestId = id;
      },
    }
  ) as unknown as StubElement;

  const markerElements = [
    buildEventMarkerElement(doc, "#ef4444;xss", 3) as unknown as StubElement,
    buildIssueMarkerElement(doc, xssScript, "#ef4444", "#ef4444", 2) as unknown as StubElement,
    buildChunkMarkerElement(doc, "javascript:alert(1)", 4) as unknown as StubElement,
  ];

  for (const root of [routeTip, stopPopup, eventPopup, issuePopup, busPopup, chunkTooltip, chunkPopup, ...markerElements]) {
    walkTree(root, (node) => {
      assert.notEqual(node.tagName, "script", "Must never create <script> elements");
      assert.notEqual(node.tagName, "img", "Must never inject <img> elements from untrusted text");
      assert.notEqual(node.tagName, "svg", "Must never inject <svg> elements from untrusted text");
      assert.equal(node.getAttribute("onclick"), undefined, "Must never set inline onclick attributes");
      const href = node.getAttribute("href");
      if (href !== undefined) {
        assert.equal(href.startsWith("/issues"), true, `Expected safe encoded /issues href, got ${href}`);
        assert.equal(href.toLowerCase().includes("javascript:"), false);
      }
    });
  }

  assert.equal(stopPopup.textContent.includes(xssImg), true);
  assert.equal(eventPopup.textContent.includes(xssScript), true);

  const buttons: StubElement[] = [];
  walkTree(chunkPopup, (node) => {
    if (node.tagName === "button") buttons.push(node);
  });
  assert.equal(buttons.length, 2);
  buttons[0].listeners.click?.[0]();
  buttons[1].listeners.click?.[0]();
  assert.equal(dispatchedId, `CHK' onclick='alert(9)'`);
  assert.equal(manifestId, `CHK' onclick='alert(9)'`);
});

test("map page source no longer attaches unsafe window globals or inline onclick attributes", () => {
  const candidates = [
    path.resolve(process.cwd(), "app/map/page.tsx"),
    path.resolve(process.cwd(), "frontend/app/map/page.tsx"),
  ];
  const mapPagePath = candidates.find((p) => fs.existsSync(p));
  assert.ok(mapPagePath, "Expected app/map/page.tsx to exist");
  const source = fs.readFileSync(mapPagePath, "utf-8");

  assert.equal(source.includes("window.__dispatchChunk"), false);
  assert.equal(source.includes("window.__viewChunkManifest"), false);
  assert.equal(source.includes('onclick="'), false);
});
