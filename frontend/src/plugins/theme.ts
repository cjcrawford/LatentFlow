/**
 * Theme / style contract on the script side: the `--lf-plugin-*` tokens read from the document
 * (`api.theme`), change notifications (`api.onThemeChange`) and accent colour helpers used by the
 * slots. The CSS side of the contract lives in src/index.css (PLUGIN STYLE CONTRACT).
 */
import { useCallback, useEffect, useRef } from 'react';
import type { SafeCall } from './errors';
import { LOG_PREFIX } from './log';
import type { PluginThemeInfo } from './types';

const TOKEN_NAMES = ['bg', 'surface', 'border', 'text', 'muted', 'accent', 'danger', 'radius'] as const;

export function readThemeInfo(): PluginThemeInfo {
  const root = document.documentElement;
  const style = getComputedStyle(root);
  const tokens = {} as Record<(typeof TOKEN_NAMES)[number], string>;
  for (const name of TOKEN_NAMES) tokens[name] = style.getPropertyValue(`--lf-plugin-${name}`).trim();
  return Object.freeze({ id: root.dataset.theme || 'obsidian', tokens: Object.freeze(tokens) });
}

const HEX_RE = /^#(?:[0-9a-f]{3}|[0-9a-f]{6})$/i;

/** Returns a 6-digit `#rrggbb` color, or `null` when `value` is not a 3/6-digit hex color. */
export function normalizeHex(value: unknown): string | null {
  if (typeof value !== 'string') return null;
  const v = value.trim();
  if (!HEX_RE.test(v)) return null;
  if (v.length === 4) return `#${v[1]}${v[1]}${v[2]}${v[2]}${v[3]}${v[3]}`.toLowerCase();
  return v.toLowerCase();
}

export const DEFAULT_ACCENT = '#38bdf8';

/** `#rrggbb` + 2-digit alpha suffix; always valid because the base is normalized first. */
export function accentWithAlpha(accent: unknown, alphaHex: string): string {
  return `${normalizeHex(accent) ?? DEFAULT_ACCENT}${alphaHex}`;
}

type ThemeCallback = (theme: PluginThemeInfo) => void;

function themeSignature(info: PluginThemeInfo): string {
  return `${info.id}|${info.tokens.accent}`;
}

/**
 * Per-module `onThemeChange` listeners, notified when `data-theme` / `data-accent` on <html>
 * changes the theme id or accent. Callbacks run through `safeCall`, so a throw stays in its module.
 */
export function useThemeListeners(enabled: boolean, safeCall: SafeCall) {
  const listeners = useRef<Map<string, Set<ThemeCallback>>>(new Map());

  const subscribe = useCallback((owner: string, cb: ThemeCallback): (() => void) => {
    if (typeof cb !== 'function') {
      console.warn(`${LOG_PREFIX} ${owner || 'host'}: onThemeChange expects a function.`);
      return () => {};
    }
    let set = listeners.current.get(owner);
    if (!set) {
      set = new Set();
      listeners.current.set(owner, set);
    }
    set.add(cb);
    return () => {
      listeners.current.get(owner)?.delete(cb);
    };
  }, []);

  const clear = useCallback(() => listeners.current.clear(), []);

  useEffect(() => {
    if (!enabled || typeof MutationObserver === 'undefined') return;
    let last = themeSignature(readThemeInfo());
    const observer = new MutationObserver(() => {
      const info = readThemeInfo();
      const sig = themeSignature(info);
      if (sig === last) return;
      last = sig;
      for (const [owner, set] of listeners.current) {
        for (const cb of Array.from(set)) safeCall(owner, 'onThemeChange', cb, info);
      }
    });
    observer.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme', 'data-accent'] });
    return () => observer.disconnect();
  }, [enabled, safeCall]);

  return { subscribe, clear };
}
