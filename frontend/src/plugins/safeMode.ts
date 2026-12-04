/** Safe mode: the operator's kill switch for module JavaScript (`?safe_mode=1` or a stored flag). */

export const SAFE_MODE_STORAGE_KEY = 'latentflow_plugins_safe_mode';

export function safeModeFromUrl(): boolean {
  try {
    const v = new URLSearchParams(window.location.search).get('safe_mode');
    return v === '1' || v === 'true';
  } catch {
    return false;
  }
}

export function safeModeFromStorage(): boolean {
  try {
    return localStorage.getItem(SAFE_MODE_STORAGE_KEY) === '1';
  } catch {
    return false;
  }
}

/** Persists the safe mode switch and reloads the page (module JS cannot be un-imported). */
export function setSafeModeAndReload(on: boolean): void {
  try {
    if (on) localStorage.setItem(SAFE_MODE_STORAGE_KEY, '1');
    else localStorage.removeItem(SAFE_MODE_STORAGE_KEY);
  } catch {
    // storage unavailable: the URL parameter still works
  }
  const url = new URL(window.location.href);
  if (!on) url.searchParams.delete('safe_mode');
  if (url.toString() === window.location.href) window.location.reload();
  else window.location.assign(url.toString());
}
