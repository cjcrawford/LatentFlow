/**
 * Studio host for custom-module UI (`custom_modules/<folder>/web/index.js` + declarative specs).
 *
 * Trust model: a module's web/index.js runs with full page privileges (as its Python runs with full
 * backend privileges); installing a module means running its code. This host isolates failures,
 * prevents id hijacking between modules, gates panel URLs, versions and freezes the API, and offers
 * safe mode. See ./types.ts for the full statement and the public API types.
 *
 * This file only wires the parts together and is the public import path for the Studio:
 *   errors.ts      failure isolation (safeCall, runtime error log)
 *   registries.ts  owner-checked registries of top bar actions, settings sections, inspector panels
 *   modalState.ts  the active module modal
 *   theme.ts       theme / style contract (tokens, onThemeChange, accents)
 *   api.ts         the frozen, per-module API object handed to modules
 *   loader.ts      fetch, safe mode, version check, import, setup / teardown, reload
 *   context.ts     React context and hooks
 *   slots/         the four slot components (top bar, modal, settings, inspector)
 *
 * Stable test anchors: every slot root renders `data-lf-plugin-slot="topbar|modal|settings|inspector"`;
 * every mounted extension renders `data-lf-plugin-id` and `data-lf-plugin-module`.
 */
import { useCallback, useMemo, type ReactNode } from 'react';
import { usePluginApis, type PluginApiDeps } from './api';
import { PluginHostContext, type PluginHostContextValue } from './context';
import { useModuleErrors } from './errors';
import { isOwnerLive, useModuleLifecycle, useModuleLoader } from './loader';
import { modalForAction, useModalState } from './modalState';
import { useRegistries } from './registries';
import { useThemeListeners } from './theme';
import type { PluginTopBarAction } from './types';
import { isApiCompatible } from './version';

export { PLUGIN_API_VERSION } from './types';
export type {
  CustomModuleRecord,
  HyperscriptChild,
  LatentFlowPluginAPI,
  PluginCleanup,
  PluginInspectorContext,
  PluginInspectorPanel,
  PluginModalSpec,
  PluginRuntimeError,
  PluginSettingsSection,
  PluginThemeInfo,
  PluginThemeTokens,
  PluginTopBarAction,
  PluginWebModule,
  UIExtensionWire,
} from './types';
export type { PluginWebState } from './loader';
export { PluginErrorBoundary, PluginFailedNotice } from './PluginBoundary';
export { usePluginHost, useHasCustomNodeAsset } from './context';
export { PluginTopBarSlot, type PluginTopBarSlotProps } from './slots/TopBarSlot';
export { PluginModalHost } from './slots/ModalHost';
export { PluginSettingsPanel } from './slots/SettingsPanel';
export { PluginInspectorSlot } from './slots/InspectorSlot';

export function PluginHostProvider({ enabled, children }: { enabled: boolean; children: ReactNode }) {
  const lifecycle = useModuleLifecycle();
  const { runtimeErrors, reportError, safeCall, clearErrors } = useModuleErrors();
  const { registrar, resetRegistries, topBarActions, settingsSections, inspectorPanels } = useRegistries();
  const { activeModal, setActiveModal, openModalFor, closeModalFor } = useModalState();
  const { subscribe: onThemeChange, clear: clearThemeListeners } = useThemeListeners(enabled, safeCall);

  const apiDeps = useMemo<PluginApiDeps>(
    () => ({
      registrar,
      openModal: openModalFor,
      closeModal: closeModalFor,
      onThemeChange,
      reportError,
      safeCall,
      generation: () => lifecycle.generation,
      isLive: (owner, gen, what) => isOwnerLive(lifecycle, owner, gen, what),
    }),
    [registrar, openModalFor, closeModalFor, onThemeChange, reportError, safeCall, lifecycle],
  );
  const { hostApi, apiFor, clearApis } = usePluginApis(apiDeps);

  const resetHostState = useCallback(() => {
    clearApis();
    clearThemeListeners();
    resetRegistries();
    setActiveModal(null);
    clearErrors();
  }, [clearApis, clearThemeListeners, resetRegistries, setActiveModal, clearErrors]);

  const { modules, assetTypes, loading, webStates, backendApiVersion, safeMode, reloadModules } = useModuleLoader({
    enabled,
    lifecycle,
    registrar,
    apiFor,
    reportError,
    safeCall,
    onReset: resetHostState,
  });

  const triggerAction = useCallback(
    (action: PluginTopBarAction) => {
      const owner = action.moduleFolder || '';
      if (typeof action.onClick === 'function') {
        safeCall(owner, `onClick '${action.id}'`, action.onClick, apiFor(owner));
        return;
      }
      const modal = modalForAction(action);
      if (modal) setActiveModal(modal);
    },
    [apiFor, safeCall, setActiveModal],
  );

  const value = useMemo<PluginHostContextValue>(
    () => ({
      modules,
      assetTypes,
      topBarActions,
      settingsSections,
      inspectorPanels,
      activeModal,
      loading,
      api: hostApi,
      reloadModules,
      triggerAction,
      apiFor,
      reportError,
      runtimeErrors,
      webStates,
      backendApiVersion,
      apiCompatible: isApiCompatible(backendApiVersion),
      safeMode,
    }),
    [
      modules,
      assetTypes,
      topBarActions,
      settingsSections,
      inspectorPanels,
      activeModal,
      loading,
      hostApi,
      reloadModules,
      triggerAction,
      apiFor,
      reportError,
      runtimeErrors,
      webStates,
      backendApiVersion,
      safeMode,
    ],
  );

  return <PluginHostContext.Provider value={value}>{children}</PluginHostContext.Provider>;
}
