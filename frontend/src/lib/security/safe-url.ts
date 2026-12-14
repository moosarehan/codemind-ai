/** Allow only http(s), mailto and same-document links; everything else (javascript:, data:, vbscript:, file:) is dropped. */
export function safeHref(href: string | null | undefined): string | null {
  if (!href) return null;
  const trimmed = href.trim();
  if (trimmed.startsWith("#")) return trimmed;
  if (trimmed.startsWith("/") && !trimmed.startsWith("//")) return trimmed;
  try {
    const u = new URL(trimmed);
    return ["http:", "https:", "mailto:"].includes(u.protocol) ? u.toString() : null;
  } catch {
    return null;
  }
}

/** True only for https://github.com links (used for "open on GitHub" buttons built from backend data). */
export function isGitHubUrl(href: string | null | undefined) {
  if (!href) return false;
  try {
    const u = new URL(href);
    return u.protocol === "https:" && u.hostname === "github.com";
  } catch {
    return false;
  }
}

/** Only same-app relative paths may be used for post-login redirects (prevents open redirects). */
export function safeNext(next: string | null | undefined, fallback = "/dashboard") {
  if (!next || !next.startsWith("/") || next.startsWith("//") || next.startsWith("/\\")) return fallback;
  return next;
}
