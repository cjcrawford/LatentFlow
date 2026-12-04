/**
 * Module loader: fetches `/api/custom-modules`, applies safe mode and the API version check,
 * registers declarative specs, imports each module's web/index.js, runs setup() under a timeout,
 * keeps its teardown, and tears everything down again on reload.
 */
import { useCallback, useEffect, useRef, useState } from 'react';
import { registerDeclarative } from './declarative';
import { isThenable, type SafeCall } from './errors';
import { LOG_PREFIX } from './log';
import type { PluginErrorReporter } from './PluginBoundary';
import type { Registrar } from './registries';
import { safeModeFromStorage, safeModeFromUrl } from './safeMode';
import type { CustomModuleRecord, LatentFlowPluginAPI, PluginWebModule, UIExtensionWire } from './types';
import { sanitizeWebEntry } from './urls';
import { isApiCompatible } from './version';

/** How long a module's setup() may run before the host moves on to the next module. */
const SETUP_TIMEOUT_MS = 10_000;

/** Per-module state of its web/index.js. */
export type PluginWebState = 'active' | 'safe_mode' | 'api_mismatch' | 'invalid_entry' | 'failed';

const EMPTY_SET: ReadonlySet<string> = new Set();

interface LoadedModule {
  api: LatentFlowPluginAPI;
  teardown?: () => unknown;
}

/** Mutable load bookkeeping, shared with the API objects (which check generation / revocation). */
export interface ModuleLifecycle {
  /** Bumped on every reload; API objects of an older generation can no longer register. */
  generation: number;
  /** Modules whose setup() timed out in this generation: their late registrations are ignored. */
  revoked: Set<string>;
  loaded: Map<string, LoadedModule>;
  loadCount: number;
  inflight: Promise<void> | null;
}

export function useModuleLifecycle(): ModuleLifecycle {
  const ref = useRef<ModuleLifecycle | null>(null);
  if (!ref.current) ref.current = { generation: 0, revoked: new Set(), loaded: new Map(), loadCount: 0, inflight: null };
  return ref.current;
}

/** Whether `owner`'s API object created in generation `gen` may still register (the host always may). */
export function isOwnerLive(lifecycle: ModuleLifecycle, owner: string, gen: number, what: string): boolean {
  if (owner === '') return true;
  if (gen !== lifecycle.generation) {
    console.warn(`${LOG_PREFIX} ${owner}: ${what} ignored, the module was reloaded (stale API object).`);
    return false;
  }
  if (lifecycle.revoked.has(owner)) {
    console.warn(`${LOG_PREFIX} ${owner}: ${what} ignored, setup() timed out and the module was marked failed.`);
    return false;
  }
  return true;
}

function withQuery(url: string, key: string, value: string): string {
  return `${url}${url.includes('?') ? '&' : '?'}${encodeURIComponent(key)}=${encodeURIComponent(value)}`;
}

interface LoaderOptions {
  enabled: boolean;
  lifecycle: ModuleLifecycle;
  registrar: Registrar;
  apiFor: (moduleFolder: string | undefined) => LatentFlowPluginAPI;
  reportError: PluginErrorReporter;
  safeCall: SafeCall;
  /** Clears host state owned elsewhere (API objects, registries, theme listeners, modal, errors). */
  onReset: () => void;
}

export function useModuleLoader({ enabled, lifecycle, registrar, apiFor, reportError, safeCall, onReset }: LoaderOptions) {
  const [modules, setModules] = useState<CustomModuleRecord[]>([]);
  const [assetTypes, setAssetTypes] = useState<ReadonlySet<string>>(EMPTY_SET);
  const [loading, setLoading] = useState(false);
  const [webStates, setWebStates] = useState<Record<string, PluginWebState>>({});
  const [backendApiVersion, setBackendApiVersion] = useState<string | null>(null);
  const [safeMode] = useState(() => {
    const fromUrl = safeModeFromUrl();
    return { active: fromUrl || safeModeFromStorage(), fromUrl };
  });

  const teardownAll = useCallback(() => {
    for (const [folder, entry] of lifecycle.loaded) {
      if (entry.teardown) safeCall(folder, 'teardown', entry.teardown);
    }
    lifecycle.loaded.clear();
    lifecycle.revoked.clear();
    onReset();
    lifecycle.generation += 1;
    setWebStates({});
  }, [lifecycle, onReset, safeCall]);

  const loadWebModule = useCallback(
    async (mod: CustomModuleRecord, entry: string): Promise<PluginWebState> => {
      const folder = mod.folder;
      const api = apiFor(folder);
      let imported: PluginWebModule;
      try {
        const url = lifecycle.loadCount > 1 ? withQuery(entry, 'lf_reload', String(lifecycle.loadCount)) : entry;
        imported = (await import(/* @vite-ignore */ url)) as PluginWebModule;
      } catch (err) {
        reportError(folder, 'import web/index.js', err);
        return 'failed';
      }
      const entryFn = typeof imported.setup === 'function' ? imported.setup : imported.default;
      let result: unknown;
      if (typeof entryFn === 'function') {
        const gen = lifecycle.generation;
        let timer: ReturnType<typeof setTimeout> | undefined;
        try {
          const ret = entryFn(api);
          if (isThenable(ret)) {
            const timedOut = new Promise<never>((_, reject) => {
              timer = setTimeout(() => {
                // Revoke before rejecting: anything setup() registers after this point is ignored,
                // and a teardown it eventually returns runs at once instead of being lost.
                if (gen === lifecycle.generation) lifecycle.revoked.add(folder);
                ret.then(
                  (late) => {
                    if (typeof late === 'function') safeCall(folder, 'teardown (late setup)', late as () => unknown);
                  },
                  () => {},
                );
                reject(new Error(`setup() did not finish within ${SETUP_TIMEOUT_MS} ms`));
              }, SETUP_TIMEOUT_MS);
            });
            result = await Promise.race([ret, timedOut]);
          } else {
            result = ret;
          }
        } catch (err) {
          reportError(folder, 'setup', err);
          lifecycle.loaded.set(folder, { api });
          return 'failed';
        } finally {
          if (timer !== undefined) clearTimeout(timer);
        }
      }
      const exportedTeardown = imported.teardown;
      const teardown =
        typeof result === 'function'
          ? (result as () => unknown)
          : typeof exportedTeardown === 'function'
            ? () => exportedTeardown(api)
            : undefined;
      lifecycle.loaded.set(folder, { api, teardown });
      return 'active';
    },
    [lifecycle, apiFor, reportError, safeCall],
  );

  const reloadModules = useCallback((): Promise<void> => {
    if (!enabled) return Promise.resolve();
    if (lifecycle.inflight) return lifecycle.inflight;
    const run = (async () => {
      setLoading(true);
      try {
        const res = await fetch('/api/custom-modules');
        if (!res.ok) return;
        const body = (await res.json()) as {
          api_version?: unknown;
          modules?: unknown;
          ui_extensions?: unknown;
          asset_types?: unknown;
        };
        const mods = (Array.isArray(body?.modules) ? body.modules : []).filter(
          (m): m is CustomModuleRecord => Boolean(m) && typeof m === 'object' && typeof (m as CustomModuleRecord).folder === 'string',
        );
        const backendVersion =
          typeof body?.api_version === 'string' || typeof body?.api_version === 'number' ? String(body.api_version) : null;
        const compatible = isApiCompatible(backendVersion);

        // Only replace the running state once the new list arrived (a failed fetch keeps plugins working).
        teardownAll();
        lifecycle.loadCount += 1;
        setModules(mods);
        setBackendApiVersion(backendVersion);
        setAssetTypes(
          new Set(Array.isArray(body?.asset_types) ? body.asset_types.filter((x): x is string => typeof x === 'string') : []),
        );

        const blocked = new Set(mods.filter((m) => m.status === 'disabled' || m.status === 'incompatible').map((m) => m.folder));

        // Declarative specs first: data only, never code. web/index.js may upgrade its own ids.
        const uiList = Array.isArray(body?.ui_extensions) ? (body.ui_extensions as UIExtensionWire[]) : [];
        for (const ext of uiList) {
          if (ext && typeof ext === 'object' && blocked.has(String(ext.module_folder ?? ''))) continue;
          registerDeclarative(ext, registrar);
        }

        const states: Record<string, PluginWebState> = {};
        for (const mod of mods) {
          if (mod.status !== 'loaded' || !mod.web_entry) continue;
          if (safeMode.active) {
            states[mod.folder] = 'safe_mode';
            continue;
          }
          if (!compatible) {
            states[mod.folder] = 'api_mismatch';
            continue;
          }
          const entry = sanitizeWebEntry(mod.web_entry, mod.folder);
          if (!entry) {
            console.warn(`${LOG_PREFIX} ${mod.folder}: refusing web entry outside its module web folder:`, mod.web_entry);
            states[mod.folder] = 'invalid_entry';
            continue;
          }
          states[mod.folder] = await loadWebModule(mod, entry);
        }
        setWebStates(states);
      } catch (err) {
        console.warn(`${LOG_PREFIX} failed loading custom modules:`, err);
      } finally {
        setLoading(false);
        lifecycle.inflight = null;
      }
    })();
    lifecycle.inflight = run;
    return run;
  }, [enabled, lifecycle, teardownAll, registrar, loadWebModule, safeMode.active]);

  useEffect(() => {
    if (enabled) void reloadModules();
  }, [enabled, reloadModules]);

  return { modules, assetTypes, loading, webStates, backendApiVersion, safeMode, reloadModules };
}
