# 04 — FRONTEND AUDIT

- **Framework:** Next.js `16.3.3` (App Router, Turbopack dev, `output: "standalone"`), React `19.2.8`, TypeScript `5.9.3`, Tailwind v4, Leaflet `1.9.4`, Recharts `3.10.1`
- **Unused Dependency:** `react-leaflet` `5.0.0` (0 imports; map uses imperative `leaflet`)

## Verification Executed (`2026-12-24`)

| Check | Result | Exit Code |
|---|---|---|
| `npx tsc --noEmit` | `0` errors | `0` |
| `npm run build` | **`22/22` routes generated** (`146 ms` static gen) | `0` |
| Unit/contract tests (CI `tsc` + `node --test`) | **`23 passed, 0 failed`** (`127.8 ms`) | `0` |
| Playwright Chromium E2E (`npm run test:e2e`) | **`5 passed, 0 failed`** (`22.0 s`, isolated `:3002` + `:8002`) | `0` |
| `npm run lint` (`eslint`) | **`16 problems (10 errors, 6 warnings)`** — **fails CI!** | `1` |
| Live `:3000` route probe (18 routes) | **`18/18` returned HTTP `200`** | `0` |

## Screen-by-Screen Functional Reality (`20` `page.tsx` Files)

| Route | Status | Notes |
|---|---|---|
| `/` | REAL | Dashboard stats, WebSocket `messageSeq` refresh, no hardcoded demo arrays (verified by unit test + Playwright). |
| `/login` | REAL | Rejects invalid creds, logs in ADMIN/VIEWER cleanly without hardcoded demo personas (Playwright test #1/#5). |
| `/map` | REAL *(Haversine)* | DOM-safe Leaflet popups (`mapPopups.ts` + `sanitize.ts`), XSS-safe, Congestion Heatmap `L.circle` toggle, 500m Road Chunks (Playwright test #3). |
| `/issues`, `/issues/[id]` | REAL | Live issue list, 500m chunk filters, consensus/evidence thumbnails, status & assignment actions. |
| `/incidents`, `/incidents/[id]` | REAL | Live safety incident records (`RASH_DRIVING`, `PEDESTRIAN_RISK`). |
| `/traffic` | REAL | Recharts visualizations, live `/api/traffic` + `/api/traffic/heatmap` (no fake 85% defaults). |
| `/analytics` | REAL | Road health, 500m chunk PCI table, OD matrix, route delays, classification summary. |
| `/fleet` | **PARTIAL / HAS DEMO PING** | Lists/creates real buses, **BUT `handleSendTelemetryPing` (`fleet/page.tsx:139-142`) uses `Math.random()` to generate fake lat/lon/speed/heading pings!** |
| `/authorities` | REAL | Department list & authority management (Playwright #4). |
| `/live` | REAL *(no synthetic POST)* | Verified no synthetic `POST /api/events` on mount (Playwright #2), renders real evidence JPEGs. |
| `/command-center` | PARTIAL | Fake static pothole bbox & 24 FPS overlay removed; live RTSP feed still unattached; labels `simulated` when flagged. |
| `/verification` | REAL | Multi-bus verification history & triggers. |
| `/consensus` | REAL | Multi-bus consensus view. |
| `/admin` | REAL | User management & RBAC (VIEWER blocked in Playwright #5). |
| `/audit-logs` | REAL | Admin-gated audit log view. |
| `/settings`, `/system`, `/demo` | REAL / DEMO-GATED | Truthful system/spatial/model status (`/system`), demo controls gated by `DEMO_MODE`. |

## Key Frontend Issues

1. **CI Lint Failure (`10 errors, 6 warnings`):** Includes `react-hooks/purity` (`fleet/page.tsx:139-142`), `react-hooks/set-state-in-effect` (`settings/page.tsx:26`, `NotificationBell.tsx:27`, `UserProfileChip.tsx:22`), and `@next/next/no-img-element` warnings (`live/page.tsx`).
2. **JWT in `localStorage` (`frontend/lib/api.ts:2,107`):** Vulnerable to XSS theft if an injection bug is ever introduced; `HttpOnly` cookie migration remains deferred (`BUG-008`).
3. **Hardcoded `"500m"` UI strings:** 12+ occurrences across `/map`, `/issues`, `/analytics` assume 500m instead of reading chunk size from API metadata.
4. **No `npm test` script:** `frontend/package.json` omits `"test"`, requiring the 2-line CI compile command to run unit tests.
5. **Minor Next.js 16 warning:** Playwright logs `scroll-behavior: smooth` without `data-scroll-behavior="smooth"` on `<html>`.
