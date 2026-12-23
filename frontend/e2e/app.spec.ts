import { expect, test } from "@playwright/test";

test.describe("UrbanSense AI Browser E2E (urbansense_test)", () => {
  test("1. /login rejects invalid credentials and logs in ADMIN cleanly without demo personas", async ({
    page,
  }) => {
    await page.goto("/login");
    await expect(page.getByText("Demo Quick Switch")).toHaveCount(0);

    await page.getByPlaceholder("e.g. admin").fill("admin_e2e");
    await page.getByPlaceholder("••••••••").fill("WrongPass123");
    await page.getByRole("button", { name: /sign in/i }).click();
    await expect(page.locator("text=/invalid|credentials|401/i").first()).toBeVisible();

    await page.getByPlaceholder("e.g. admin").fill("admin_e2e");
    await page.getByPlaceholder("••••••••").fill("AdminPass123!");
    await page.getByRole("button", { name: /sign in/i }).click();

    await expect(page).toHaveURL(/\/$/);
    await expect(page.getByText("admin_e2e").first()).toBeVisible();
  });

  test("2. /live does NOT emit synthetic POST /api/events on mount and renders real evidence JPEG", async ({
    page,
  }) => {
    const postEventRequests: string[] = [];
    const pageErrors: string[] = [];
    page.on("pageerror", (err) => pageErrors.push(err.message));
    page.on("request", (req) => {
      if (req.method() === "POST" && req.url().includes("/api/events")) {
        postEventRequests.push(req.url());
      }
    });

    await page.goto("/live");
    await expect(page.getByText("evt_e2e_001").first()).toBeVisible();

    // Wait >3s to prove no interval auto-generates fake POTHOLE POSTs
    await page.waitForTimeout(3_500);
    expect(postEventRequests).toEqual([]);

    const evidenceImg = page.locator('img[src*="e2e_smoke_sample.jpg"]').first();
    await expect(evidenceImg).toBeVisible();
    const loaded = await evidenceImg.evaluate(
      (img: HTMLImageElement) => img.complete && img.naturalWidth > 0
    );
    expect(loaded).toBe(true);
    expect(pageErrors).toEqual([]);
  });

  test("3. /map Leaflet renders safely against XSS payload and toggles Congestion Heatmap & 500m Chunks", async ({
    page,
  }) => {
    const pageErrors: string[] = [];
    page.on("pageerror", (err) => pageErrors.push(err.message));

    await page.goto("/map");
    await expect(page.getByText("GIS Command Center")).toBeVisible();
    await expect(page.locator("#layer-btn-heatmap")).toBeVisible();
    await expect(page.locator("#layer-btn-chunks")).toBeVisible();

    // Switch to Road Issues layer and open popup containing seeded XSS payload
    await page.locator("#layer-btn-issues").click();
    const marker = page.locator(".leaflet-marker-icon").first();
    await expect(marker).toBeVisible();
    await marker.click({ force: true });

    const popup = page.locator(".leaflet-popup-content").first();
    await expect(popup).toBeVisible();
    await expect(popup).toContainText("FC Road XSS Probe");
    // XSS payload must remain harmless text, never executing an inline onerror handler
    const xssFlag = await page.evaluate(() => (window as unknown as { __xssTriggered?: number }).__xssTriggered);
    expect(xssFlag).toBeUndefined();
    expect(await popup.locator("img[src='x']").count()).toBe(0);

    // Toggle Congestion Heatmap & 500m Road Chunks
    await page.locator("#layer-btn-heatmap").click();
    await expect(page.locator(".leaflet-overlay-pane svg").first()).toBeAttached();

    await page.locator("#layer-btn-chunks").click();
    await expect(page.getByText("LINEAR HIGHWAY CHAINAGE STRIP")).toBeVisible();
    expect(pageErrors).toEqual([]);
  });

  test("4. Core dashboard & role-gated pages render real test DB records without runtime errors", async ({
    page,
  }) => {
    const pageErrors: string[] = [];
    page.on("pageerror", (err) => pageErrors.push(err.message));

    // Sign in as ADMIN first
    await page.goto("/login");
    await page.getByPlaceholder("e.g. admin").fill("admin_e2e");
    await page.getByPlaceholder("••••••••").fill("AdminPass123!");
    await page.getByRole("button", { name: /sign in/i }).click();
    await expect(page).toHaveURL(/\/$/);

    // /issues + real evidence thumbnail
    await page.goto("/issues");
    await expect(page.getByText("ISS-E2E-001").first()).toBeVisible();
    const thumb = page.locator('img[src*="e2e_smoke_sample.jpg"]').first();
    await expect(thumb).toBeVisible();
    expect(
      await thumb.evaluate((img: HTMLImageElement) => img.complete && img.naturalWidth > 0)
    ).toBe(true);

    // /authorities
    await page.goto("/authorities");
    await expect(page.getByText("Municipal Authority Dispatch")).toBeVisible();
    await expect(page.getByText("ISS-E2E-001").first()).toBeVisible();

    // /analytics & /traffic
    await page.goto("/analytics");
    await expect(page.getByText("Municipal Infrastructure Analytics")).toBeVisible();
    await page.goto("/traffic");
    await expect(page.getByText("Traffic Density & Corridor Analytics")).toBeVisible();

    // /fleet
    await page.goto("/fleet");
    await expect(page.getByText("MH-12-E2E-01").first()).toBeVisible();

    // /admin
    await page.goto("/admin");
    await expect(page.getByText("Registered Operator Accounts")).toBeVisible();
    await expect(page.getByText("auth_e2e").first()).toBeVisible();

    // /verification
    await page.goto("/verification");
    await expect(page.getByText("ISS-E2E-002").first()).toBeVisible();

    // /system
    await page.goto("/system");
    await expect(page.getByText("System Infrastructure Diagnostics")).toBeVisible();
    await expect(page.getByText("PostGIS Fallback")).toBeVisible();
    await expect(page.getByText("Neural Network Weights & Diagnostics")).toBeVisible();

    // / (main operations dashboard)
    await page.goto("/");
    await expect(page.getByText("MH-12-E2E-01").first()).toBeVisible();

    expect(pageErrors).toEqual([]);
  });

  test("5. VIEWER role login enforces client RBAC on /admin and shows VIEWER badge", async ({
    page,
  }) => {
    const pageErrors: string[] = [];
    page.on("pageerror", (err) => pageErrors.push(err.message));

    await page.goto("/login");
    await page.getByPlaceholder("e.g. admin").fill("viewer_e2e");
    await page.getByPlaceholder("••••••••").fill("ViewerPass123!");
    await page.getByRole("button", { name: /sign in/i }).click();
    await expect(page).toHaveURL(/\/$/);
    await expect(page.getByText("viewer_e2e").first()).toBeVisible();

    await page.goto("/admin");
    await expect(page.getByText("Admin access required — your role is VIEWER.")).toBeVisible();
    expect(pageErrors).toEqual([]);
  });
});
