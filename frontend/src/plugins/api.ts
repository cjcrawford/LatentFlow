/**
 * The API object handed to modules: one frozen object per module folder, scoped so that every
 * registration is owned by that module, every callback is isolated, and an object from an older
 * load generation (or of a module whose setup() timed out) can no longer register anything.
 */
import { useCallback, useMemo, useRef } from 'react';
import { createDomElement, type ListenerWrapper } from './dom';
import type { SafeCall } from './errors';
import { fetchJson } from './fetchJson';
import type { PluginErrorReporter } from './PluginBoundary';
import type { Registrar } from './registries';
import { readThemeInfo } from './theme';
import { PLUGIN_API_VERSION, type HyperscriptChild, type LatentFlowPluginAPI, type PluginThemeInfo } from './types';

export interface PluginApiDeps {
  registrar: Registrar;
  openModal: (owner: string, raw: unknown) => void;
  closeModal: (owner: string) => void;
  onThemeChange: (owner: string, cb: (theme: PluginThemeInfo) => void) => () => void;
  reportError: PluginErrorReporter;
  safeCall: SafeCall;
  /** Current load generation; an API object remembers the one it was created in. */
  generation: () => number;
  /** `false` (after logging why) when `owner`'s object of generation `gen` may no longer register. */
  isLive: (owner: string, gen: number, what: string) => boolean;
}

export function createPluginApi(owner: string, deps: PluginApiDeps): LatentFlowPluginAPI {
  const gen = deps.generation();
  const guarded = (where: string, fn: (raw: unknown) => void) => (raw: unknown) => {
    if (!deps.isLive(owner, gen, where)) return;
    try {
      fn(raw);
    } catch (err) {
      deps.reportError(owner, where, err);
    }
  };
  const wrapListener: ListenerWrapper = (handler) =>
    function wrapped(this: unknown, ev: Event) {
      deps.safeCall(owner, 'event handler', (e: Event) => handler.call(this, e), ev);
    };
  const { registrar } = deps;
  const api = {
    registerTopBarAction: guarded('registerTopBarAction', (raw) => registrar.addTopBarAction(owner, raw)),
    registerSettingsSection: guarded('registerSettingsSection', (raw) => registrar.addSettingsSection(owner, raw)),
    registerInspectorPanel: guarded('registerInspectorPanel', (raw) => registrar.addInspectorPanel(owner, raw)),
    openModal: guarded('openModal', (raw) => deps.openModal(owner, raw)),
    closeModal: () => deps.closeModal(owner),
    fetchJson,
    h: (tag: string, props?: Record<string, unknown> | null, ...kids: HyperscriptChild[]) =>
      createDomElement(owner ? wrapListener : null, tag, props, ...kids),
    version: PLUGIN_API_VERSION,
    moduleFolder: owner,
    onThemeChange: (cb: (theme: PluginThemeInfo) => void) => deps.onThemeChange(owner, cb),
  };
  Object.defineProperty(api, 'theme', { get: readThemeInfo, enumerable: true });
  return Object.freeze(api) as unknown as LatentFlowPluginAPI;
}

/** Host object (`''`) plus a cache of one scoped object per module folder. */
export function usePluginApis(deps: PluginApiDeps) {
  const apis = useRef<Map<string, LatentFlowPluginAPI>>(new Map());
  const hostApi = useMemo(() => createPluginApi('', deps), [deps]);

  const apiFor = useCallback(
    (moduleFolder: string | undefined): LatentFlowPluginAPI => {
      const owner = moduleFolder || '';
      if (!owner) return hostApi;
      let api = apis.current.get(owner);
      if (!api) {
        api = createPluginApi(owner, deps);
        apis.current.set(owner, api);
      }
      return api;
    },
    [hostApi, deps],
  );

  const clearApis = useCallback(() => apis.current.clear(), []);

  return { hostApi, apiFor, clearApis };
}
