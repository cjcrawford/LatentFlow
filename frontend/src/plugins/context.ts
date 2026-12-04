/** React context the provider fills and every slot reads, plus the public hooks over it. */
import { createContext, useContext } from 'react';
import type { PluginWebState } from './loader';
import type { PluginErrorReporter } from './PluginBoundary';
import type {
  CustomModuleRecord,
  LatentFlowPluginAPI,
  PluginInspectorPanel,
  PluginModalSpec,
  PluginRuntimeError,
  PluginSettingsSection,
  PluginTopBarAction,
} from './types';

export interface PluginHostContextValue {
  modules: CustomModuleRecord[];
  assetTypes: ReadonlySet<string>;
  topBarActions: PluginTopBarAction[];
  settingsSections: PluginSettingsSection[];
  inspectorPanels: PluginInspectorPanel[];
  activeModal: PluginModalSpec | null;
  loading: boolean;
  /** The host's own API object (moduleFolder ''); modules each receive their own scoped object. */
  api: LatentFlowPluginAPI;
  reloadModules: () => Promise<void>;
  triggerAction: (action: PluginTopBarAction) => void;
  /** Scoped, frozen API object for a module folder (`''` returns the host object). */
  apiFor: (moduleFolder: string | undefined) => LatentFlowPluginAPI;
  reportError: PluginErrorReporter;
  runtimeErrors: Readonly<Record<string, PluginRuntimeError[]>>;
  webStates: Readonly<Record<string, PluginWebState>>;
  /** Plugin API version reported by the backend (`null` when the backend did not send one). */
  backendApiVersion: string | null;
  apiCompatible: boolean;
  safeMode: { active: boolean; fromUrl: boolean };
}

export const PluginHostContext = createContext<PluginHostContextValue | null>(null);

export function usePluginHost() {
  return useContext(PluginHostContext);
}

export function useHasCustomNodeAsset(nodeType: string): boolean {
  const ctx = useContext(PluginHostContext);
  return Boolean(ctx?.assetTypes.has(nodeType));
}
