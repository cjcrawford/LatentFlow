/** `api.fetchJson`: same-origin JSON helper given to modules. */

/** Same-origin JSON helper. Reads the body once; 204 / empty bodies resolve to `undefined`. */
export async function fetchJson<T = unknown>(url: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers || {});
  if (typeof init?.body === 'string' && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json');
  }
  const res = await fetch(url, { ...init, headers });
  const text = res.status === 204 || res.status === 205 ? '' : await res.text();
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    if (text) {
      try {
        const body = JSON.parse(text) as { detail?: unknown };
        if (body && body.detail !== undefined && body.detail !== null) {
          detail = typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail);
        } else {
          detail = text.slice(0, 240);
        }
      } catch {
        detail = text.slice(0, 240);
      }
    }
    throw new Error(detail);
  }
  if (!text.trim()) return undefined as T;
  return JSON.parse(text) as T;
}
