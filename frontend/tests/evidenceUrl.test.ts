import test from "node:test";
import assert from "node:assert/strict";
import { getEvidenceImageUrl } from "../lib/api";

test("getEvidenceImageUrl aligns relative /data/evidence and bare paths without duplicate /api or prefix", () => {
  assert.equal(
    getEvidenceImageUrl("/data/evidence/ev_123.jpg", "https://api.urbansense.example"),
    "https://api.urbansense.example/data/evidence/ev_123.jpg"
  );
  assert.equal(
    getEvidenceImageUrl("data/evidence/ev_123.jpg", "https://api.urbansense.example/"),
    "https://api.urbansense.example/data/evidence/ev_123.jpg"
  );
  assert.equal(
    getEvidenceImageUrl("/api/data/evidence/ev_123.webp", "https://api.urbansense.example/api/"),
    "https://api.urbansense.example/data/evidence/ev_123.webp"
  );
  assert.equal(
    getEvidenceImageUrl("ev_123.jpg", "http://localhost:8000"),
    "http://localhost:8000/data/evidence/ev_123.jpg"
  );
});

test("getEvidenceImageUrl normalizes legacy /evidence/ path onto /data/evidence/", () => {
  assert.equal(
    getEvidenceImageUrl("/evidence/EVT-BUS-001.webp", "https://backend.singularity.dev/api"),
    "https://backend.singularity.dev/data/evidence/EVT-BUS-001.webp"
  );
});

test("getEvidenceImageUrl preserves valid http/https URLs and rejects unsafe schemes or traversal", () => {
  assert.equal(
    getEvidenceImageUrl("https://cdn.urbansense.example/data/evidence/ev_1.jpg"),
    "https://cdn.urbansense.example/data/evidence/ev_1.jpg"
  );
  assert.equal(getEvidenceImageUrl(null), "");
  assert.equal(getEvidenceImageUrl(undefined), "");
  assert.equal(getEvidenceImageUrl("   "), "");
  assert.equal(getEvidenceImageUrl("javascript:alert(1)"), "");
  assert.equal(getEvidenceImageUrl("data:text/html,<script>alert(1)</script>"), "");
  assert.equal(getEvidenceImageUrl("vbscript:msgbox(1)"), "");
  assert.equal(getEvidenceImageUrl("file:///etc/passwd"), "");
  assert.equal(getEvidenceImageUrl("//evil.example/payload.jpg"), "");
  assert.equal(getEvidenceImageUrl("../secrets.txt"), "");
  assert.equal(getEvidenceImageUrl("/data/evidence/../../etc/passwd"), "");
  assert.equal(getEvidenceImageUrl("\\data\\evidence\\bad.jpg"), "");
});
