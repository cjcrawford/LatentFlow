/** URL gates: which panel URLs may be framed and which script entries may be imported. */

/** Only module web files served by the backend may be framed or imported from the Studio origin. */
export const MODULE_WEB_PREFIX = '/api/custom-modules/web/';

/**
 * Gate for every URL rendered in an iframe.
 * Allowed: same-origin `/api/custom-modules/web/...` (after URL normalization, so `..` cannot escape),
 * or an absolute http(s) URL exactly as the backend passed it through (the backend gates those).
 * Never: `javascript:`, `data:`, `blob:`, protocol-relative URLs, or other same-origin paths.
 */
export function sanitizePanelUrl(raw: unknown): string | undefined {
  if (typeof raw !== 'string') return undefined;
  const value = raw.trim();
  if (!value) return undefined;
  let url: URL;
  try {
    url = new URL(value, window.location.origin);
  } catch {
    return undefined;
  }
  if (url.protocol !== 'http:' && url.protocol !== 'https:') return undefined;
  if (url.origin === window.location.origin) {
    return url.pathname.startsWith(MODULE_WEB_PREFIX) ? `${url.pathname}${url.search}${url.hash}` : undefined;
  }
  return /^https?:\/\//i.test(value) ? url.href : undefined;
}

/** A module's script entry must be its own same-origin `/api/custom-modules/web/<folder>/` file. */
export function sanitizeWebEntry(raw: unknown, folder: string): string | undefined {
  if (typeof raw !== 'string' || !raw.trim() || !folder) return undefined;
  let url: URL;
  try {
    url = new URL(raw.trim(), window.location.origin);
  } catch {
    return undefined;
  }
  if (url.origin !== window.location.origin) return undefined;
  const prefix = `${MODULE_WEB_PREFIX}${encodeURIComponent(folder)}/`;
  const plainPrefix = `${MODULE_WEB_PREFIX}${folder}/`;
  if (!url.pathname.startsWith(prefix) && !url.pathname.startsWith(plainPrefix)) return undefined;
  return `${url.pathname}${url.search}`;
}
