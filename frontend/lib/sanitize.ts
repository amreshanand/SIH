const SAFE_HEX_COLOR_RE = /^#[0-9a-fA-F]{3,8}$/;
const SAFE_NAMED_COLOR_RE = /^[a-zA-Z]{3,20}$/;

const HTML_ESCAPE_MAP: Record<string, string> = {
  "&": "&amp;",
  "<": "&lt;",
  ">": "&gt;",
  '"': "&quot;",
  "'": "&#39;",
  "`": "&#96;",
};

/**
 * Escape untrusted values for safe HTML text interpolation when DOM nodes are not used.
 */
export function escapeHtml(value: unknown): string {
  if (value === null || value === undefined) return "";
  return String(value).replace(/[&<>"'`]/g, (ch) => HTML_ESCAPE_MAP[ch] ?? ch);
}

/**
 * Convert nullable or empty values into a safe display string.
 */
export function safeText(value: unknown, fallback = ""): string {
  if (value === null || value === undefined) return fallback;
  const text = String(value);
  return text.length > 0 ? text : fallback;
}

/**
 * Restrict dynamic CSS colors to valid hex codes or simple color keywords.
 */
export function sanitizeColor(color: unknown, fallback = "#888888"): string {
  if (typeof color !== "string") return fallback;
  const trimmed = color.trim();
  if (SAFE_HEX_COLOR_RE.test(trimmed) || SAFE_NAMED_COLOR_RE.test(trimmed)) {
    return trimmed;
  }
  return fallback;
}

/**
 * Validate URLs before rendering them in links or media attributes.
 * Allows single-slash relative routes (excluding protocol-relative `//`) and `http:` / `https:` URLs.
 * Rejects `javascript:`, `data:`, `vbscript:`, control-character obfuscation, and empty values.
 */
export function safeHref(rawUrl: unknown, fallback = "#"): string {
  if (typeof rawUrl !== "string") return fallback;

  // Strip ASCII control chars and leading/trailing whitespace before scheme inspection
  // to defeat obfuscations like "  java\tscript:alert(1)".
  const normalized = rawUrl.replace(/[\u0000-\u001F\u007F]+/g, "").trim();
  if (!normalized || normalized.includes("\\")) {
    return fallback;
  }

  if (normalized.startsWith("/")) {
    // Disallow protocol-relative redirects such as //attacker.example
    if (normalized.startsWith("//")) return fallback;
    return normalized;
  }

  try {
    const parsed = new URL(normalized);
    if (parsed.protocol === "http:" || parsed.protocol === "https:") {
      return parsed.toString();
    }
  } catch {
    return fallback;
  }

  return fallback;
}
