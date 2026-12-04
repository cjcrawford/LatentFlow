/**
 * Registries of what modules add to the Studio (top bar actions, settings sections, inspector
 * panels): validated, upserted by id, and owner-checked so one module cannot hijack another
 * module's (or the host's) id.
 */
import { useCallback, useMemo, useRef, useState } from 'react';
import { LOG_PREFIX } from './log';
import { normalizeInspectorPanel, normalizeSettingsSection, normalizeTopBarAction } from './normalize';
import type { PluginInspectorPanel, PluginSettingsSection, PluginTopBarAction } from './types';

/**
 * Inserts or updates `item` by id. An id already owned by a different module is rejected, so one
 * module cannot replace another module's (or the host's) entry. The same owner may upgrade its own
 * entry (e.g. web/index.js adding `renderModal` to a declarative top bar spec with the same id).
 */
export function upsertOwned<T extends { id: string; moduleFolder?: string }>(
  map: Map<string, T>,
  item: T,
  kind: string,
): boolean {
  const existing = map.get(item.id);
  const owner = item.moduleFolder ?? '';
  if (existing && (existing.moduleFolder ?? '') !== owner) {
    console.warn(
      `${LOG_PREFIX} ${kind} '${item.id}' is owned by '${existing.moduleFolder || 'host'}'; ` +
        `registration from '${owner || 'host'}' rejected.`,
    );
    return false;
  }
  map.set(item.id, existing ? { ...existing, ...item } : item);
  return true;
}

interface Registries {
  topbar: Map<string, PluginTopBarAction>;
  settings: Map<string, PluginSettingsSection>;
  inspector: Map<string, PluginInspectorPanel>;
}

function newRegistries(): Registries {
  return { topbar: new Map(), settings: new Map(), inspector: new Map() };
}

/** The registration functions shared by declarative specs and module API objects. */
export interface Registrar {
  addTopBarAction: (owner: string, raw: unknown) => void;
  addSettingsSection: (owner: string, raw: unknown) => void;
  addInspectorPanel: (owner: string, raw: unknown) => void;
}

export function useRegistries() {
  const registries = useRef<Registries>(newRegistries());
  const [registryRev, setRegistryRev] = useState(0);
  const bump = useCallback(() => setRegistryRev((r) => r + 1), []);

  const addTopBarAction = useCallback(
    (owner: string, raw: unknown) => {
      const item = normalizeTopBarAction(raw, owner, registries.current.topbar);
      if (item && upsertOwned(registries.current.topbar, item, 'top bar action')) bump();
    },
    [bump],
  );

  const addSettingsSection = useCallback(
    (owner: string, raw: unknown) => {
      const item = normalizeSettingsSection(raw, owner, registries.current.settings);
      if (item && upsertOwned(registries.current.settings, item, 'settings section')) bump();
    },
    [bump],
  );

  const addInspectorPanel = useCallback(
    (owner: string, raw: unknown) => {
      const item = normalizeInspectorPanel(raw, owner);
      if (item && upsertOwned(registries.current.inspector, item, 'inspector panel')) bump();
    },
    [bump],
  );

  /** Drops every registration (module reload). */
  const resetRegistries = useCallback(() => {
    registries.current = newRegistries();
    bump();
  }, [bump]);

  // registryRev is the change signal for the ref-held registries.
  const topBarActions = useMemo(() => Array.from(registries.current.topbar.values()), [registryRev]); // eslint-disable-line react-hooks/exhaustive-deps
  const settingsSections = useMemo(() => Array.from(registries.current.settings.values()), [registryRev]); // eslint-disable-line react-hooks/exhaustive-deps
  const inspectorPanels = useMemo(() => Array.from(registries.current.inspector.values()), [registryRev]); // eslint-disable-line react-hooks/exhaustive-deps

  const registrar = useMemo<Registrar>(
    () => ({ addTopBarAction, addSettingsSection, addInspectorPanel }),
    [addTopBarAction, addSettingsSection, addInspectorPanel],
  );

  return { registrar, resetRegistries, topBarActions, settingsSections, inspectorPanels };
}
