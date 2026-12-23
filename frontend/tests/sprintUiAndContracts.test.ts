import { readFileSync } from "node:fs";
import { join } from "node:path";
import assert from "node:assert/strict";
import test from "node:test";

const ROOT = process.cwd();

test("Main dashboard app/page.tsx removes hardcoded DEFAULT_DEMO and FLEET_STATUS mocks", () => {
  const src = readFileSync(join(ROOT, "app/page.tsx"), "utf-8");
  assert.doesNotMatch(src, /DEFAULT_DEMO_STATS|DEFAULT_DEMO_ISSUES|DEFAULT_DEMO_INCIDENTS|DEFAULT_DEMO_EVENTS|FLEET_STATUS/);
  assert.match(src, /api\.getBusLocations\(\)/);
  assert.match(src, /setEvents\(eventsRes\.value\?\.events \|\| \[\]\)/);
  assert.match(src, /\[messageSeq,\s*refreshStats\]/);
});

test("Command center removes static fake pothole bounding box and fake 24 FPS overlay", () => {
  const src = readFileSync(join(ROOT, "app/command-center/page.tsx"), "utf-8");
  assert.doesNotMatch(src, /POTHOLE 0\.88 \(76\.4cm\)/);
  assert.doesNotMatch(src, /LIVE 24 FPS/);
  assert.doesNotMatch(src, /5\/5 CHANNELS ACTIVE/);
  assert.match(src, /SAMPLE RECORDED PREVIEW/);
});

test("Traffic & Analytics remove fake 85% confidence and static 103.0 km / 92.5% fallbacks", () => {
  const traffic = readFileSync(join(ROOT, "app/traffic/page.tsx"), "utf-8");
  assert.doesNotMatch(traffic, /e\.confidence \|\| 0\.85|:\s*85,/);

  const analytics = readFileSync(join(ROOT, "app/analytics/page.tsx"), "utf-8");
  assert.doesNotMatch(analytics, /"103\.0 km"|"92\.5%"|All 206 road chunks are at 100% PCI health/);
});

test("BUG-020: Map includes snapPrecision clustering dep & safe coords; Issues matches consensus_level & failedThumbs", () => {
  const map = readFileSync(join(ROOT, "app/map/page.tsx"), "utf-8");
  assert.match(map, /\[events, issues, busLocations, roadChunks, heatmapPoints, activeLayer, selectedRoute, selectedChunkId, mapReady, snapPrecision,/);
  assert.match(map, /Number\.isFinite\(item\.latitude\)/);
  assert.doesNotMatch(map, /"103\.0 km"|"92\.5%"/);

  const issues = readFileSync(join(ROOT, "app/issues/page.tsx"), "utf-8");
  assert.match(issues, /"REOPENED"/);
  assert.match(issues, /issue\.consensus_level === filter/);
  assert.match(issues, /failedThumbs/);

  const ver = readFileSync(join(ROOT, "app/verification/page.tsx"), "utf-8");
  assert.match(ver, /v\.result === "RESOLVED" \|\| v\.result === "CONFIRMED"/);
  assert.doesNotMatch(ver, /v\.result === "CLEARED"/);
});

test("TopHeader defaults continuous demo loop off and queries live active bus counts", () => {
  const hdr = readFileSync(join(ROOT, "components/layout/TopHeader.tsx"), "utf-8");
  assert.match(hdr, /useState\(false\)/);
  assert.doesNotMatch(hdr, /6 BUSES SENSING/);
  assert.match(hdr, /api\.getDashboardStats\(\)/);
});

test("Map renders spatial congestion heatmap layer and UI fixes Card dynamic accent & error banners", () => {
  const mapSrc = readFileSync(join(ROOT, "app/map/page.tsx"), "utf-8");
  assert.match(mapSrc, /api\.getTrafficHeatmap\(\)/);
  assert.match(mapSrc, /Congestion Heatmap/);
  assert.match(mapSrc, /L\.circle\(/);
  assert.doesNotMatch(mapSrc, /py-0\.2/);

  const cardSrc = readFileSync(join(ROOT, "components/ui/Card.tsx"), "utf-8");
  assert.doesNotMatch(cardSrc, /via-\$\{color\}/);

  const authSrc = readFileSync(join(ROOT, "app/authorities/page.tsx"), "utf-8");
  assert.match(authSrc, /consensus_level/);
  assert.match(authSrc, /errorMsg/);

  const anaSrc = readFileSync(join(ROOT, "app/analytics/page.tsx"), "utf-8");
  assert.match(anaSrc, /loadError/);
});
