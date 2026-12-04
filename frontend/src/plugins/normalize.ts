/**
 * Input validation for registrations: modules are plain JS, so every spec they pass (top bar
 * action, settings section, inspector panel, modal) is checked and reduced to a known shape here.
 * Invalid input is dropped with a console warning, never thrown.
 */
import { LOG_PREFIX } from './log';
import { normalizeHex } from './theme';
import type { PluginInspectorPanel, PluginModalSpec, PluginSettingsSection, PluginTopBarAction } from './types';
import { sanitizePanelUrl } from './urls';

// Keep in sync with _CSS_LEN_RE in backend/latentflow/core/custom_modules/ui.py.
const CSS_LENGTH_RE = /^\d{1,5}(?:\.\d{1,3})?(?:px|rem|em|vw|vh|%)$/;

function cssLength(value: unknown): string | undefined {
  return typeof value === 'string' && CSS_LENGTH_RE.test(value.trim()) ? value.trim() : undefined;
}

function str(value: unknown): string | undefined {
  if (typeof value === 'string') return value;
  if (typeof value === 'number') return String(value);
  return undefined;
}

function fn<F>(value: unknown): F | undefined {
  return typeof value === 'function' ? (value as F) : undefined;
}

/** Drops keys whose value is `undefined` so an owner-checked merge never erases earlier fields. */
function compact<T extends object>(obj: T): T {
  const out = {} as Record<string, unknown>;
  for (const [k, v] of Object.entries(obj)) if (v !== undefined) out[k] = v;
  return out as unknown as T;
}

function warnDrop(kind: string, owner: string, reason: string, value: unknown): null {
  console.warn(`${LOG_PREFIX} ${owner || 'host'}: ignored ${kind} registration (${reason}).`, value);
  return null;
}

function idOf(raw: Record<string, unknown>): string | null {
  return typeof raw.id === 'string' && raw.id.trim() ? raw.id.trim() : null;
}

/**
 * The value an entry keeps when an upgrade omits its label / title: the owner's existing entry
 * (e.g. the declarative title from Python), else the id. A partial upgrade never resets it.
 */
function previousOwned<T extends { moduleFolder?: string }>(
  existing: Map<string, T> | undefined,
  id: string,
  owner: string,
): T | undefined {
  const prev = existing?.get(id);
  return prev && (prev.moduleFolder ?? '') === owner ? prev : undefined;
}

export function normalizeTopBarAction(
  raw: unknown,
  owner: string,
  existing?: Map<string, PluginTopBarAction>,
): PluginTopBarAction | null {
  if (!raw || typeof raw !== 'object') return warnDrop('top bar action', owner, 'not an object', raw);
  const r = raw as Record<string, unknown>;
  const id = idOf(r);
  if (!id) return warnDrop('top bar action', owner, 'missing string id', raw);
  return compact<PluginTopBarAction>({
    id,
    label: str(r.label) ?? str(r.title) ?? previousOwned(existing, id, owner)?.label ?? id,
    subtitle: str(r.subtitle),
    icon: str(r.icon),
    accent: normalizeHex(r.accent) ?? undefined,
    moduleFolder: owner,
    maxWidth: cssLength(r.maxWidth),
    panelUrl: sanitizePanelUrl(r.panelUrl),
    renderModal: fn<PluginTopBarAction['renderModal']>(r.renderModal),
    onClick: fn<PluginTopBarAction['onClick']>(r.onClick),
  });
}

export function normalizeSettingsSection(
  raw: unknown,
  owner: string,
  existing?: Map<string, PluginSettingsSection>,
): PluginSettingsSection | null {
  if (!raw || typeof raw !== 'object') return warnDrop('settings section', owner, 'not an object', raw);
  const r = raw as Record<string, unknown>;
  const id = idOf(r);
  if (!id) return warnDrop('settings section', owner, 'missing string id', raw);
  return compact<PluginSettingsSection>({
    id,
    title: str(r.title) ?? previousOwned(existing, id, owner)?.title ?? id,
    description: str(r.description),
    moduleFolder: owner,
    panelUrl: sanitizePanelUrl(r.panelUrl),
    render: fn<PluginSettingsSection['render']>(r.render),
  });
}

export function normalizeInspectorPanel(raw: unknown, owner: string): PluginInspectorPanel | null {
  if (!raw || typeof raw !== 'object') return warnDrop('inspector panel', owner, 'not an object', raw);
  const r = raw as Record<string, unknown>;
  const id = idOf(r);
  if (!id) return warnDrop('inspector panel', owner, 'missing string id', raw);
  const nodeTypes = Array.isArray(r.nodeTypes) ? r.nodeTypes.filter((x): x is string => typeof x === 'string') : [];
  const render = fn<PluginInspectorPanel['render']>(r.render);
  const panelUrl = sanitizePanelUrl(r.panelUrl);
  if (!render && !panelUrl) return warnDrop('inspector panel', owner, 'needs a render function or panelUrl', raw);
  return compact<PluginInspectorPanel>({
    id,
    title: str(r.title),
    nodeTypes,
    moduleFolder: owner,
    panelUrl,
    render,
  });
}

export function normalizeModalSpec(raw: unknown, owner: string): PluginModalSpec | null {
  if (!raw || typeof raw !== 'object') return warnDrop('modal', owner, 'not an object', raw);
  const r = raw as Record<string, unknown>;
  const id = idOf(r);
  if (!id) return warnDrop('modal', owner, 'missing string id', raw);
  return compact<PluginModalSpec>({
    id,
    title: str(r.title) ?? id,
    subtitle: str(r.subtitle),
    icon: str(r.icon),
    accent: normalizeHex(r.accent) ?? undefined,
    maxWidth: cssLength(r.maxWidth),
    panelUrl: sanitizePanelUrl(r.panelUrl),
    moduleFolder: owner,
    render: fn<PluginModalSpec['render']>(r.render),
  });
}
