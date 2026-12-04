/** Settings slot: the Settings -> Plugins tab (module list, safe mode, API version, module sections). */
import { AlertTriangle, RefreshCw, ShieldAlert, XCircle } from 'lucide-react';
import { useCallback } from 'react';
import { useI18n } from '../../i18n';
import { usePluginHost } from '../context';
import { DomMount, PluginErrorBoundary, PluginFrame } from '../PluginBoundary';
import { setSafeModeAndReload } from '../safeMode';
import { PLUGIN_API_VERSION, type PluginSettingsSection } from '../types';
import { ModuleCard } from './ModuleCard';

function SafeModeBanner() {
  const ctx = usePluginHost();
  const { t } = useI18n();
  if (!ctx) return null;
  const { active, fromUrl } = ctx.safeMode;
  return (
    <div
      className={`lf-plugin-host-notice ${active ? 'lf-plugin-host-notice-warn' : ''} flex-wrap justify-between`}
      data-lf-plugin-safe-mode={active ? 'on' : 'off'}
    >
      <div className="flex items-start gap-2 min-w-0 flex-1">
        <ShieldAlert className="w-3.5 h-3.5 shrink-0 mt-0.5" />
        <div className="min-w-0">
          <div className="font-semibold">{t('plugins.safe_mode_title')}</div>
          <div>{active ? t('plugins.safe_mode_on') : t('plugins.safe_mode_off_hint')}</div>
          {active && fromUrl && <div className="lf-plugin-muted">{t('plugins.safe_mode_url')}</div>}
        </div>
      </div>
      <button type="button" className="lf-plugin-btn shrink-0" onClick={() => setSafeModeAndReload(!active)}>
        {active ? t('plugins.safe_mode_disable') : t('plugins.safe_mode_enable')}
      </button>
    </div>
  );
}

/** Studio Settings -> Plugins tab: lists all discovered custom_modules and renders custom settings sections. */
export function PluginSettingsPanel() {
  const ctx = usePluginHost();
  const { t } = useI18n();
  if (!ctx) return null;
  const hostErrors = ctx.runtimeErrors[''] ?? [];

  return (
    <div className="space-y-4" data-lf-plugin-slot="settings">
      <div className="flex items-center justify-between gap-2">
        <div>
          <h3 className="text-xs font-bold uppercase tracking-wider">{t('plugins.installed_title')}</h3>
          <p className="lf-plugin-muted text-[11px] mt-0.5">{t('plugins.installed_subtitle')}</p>
          <p className="lf-plugin-muted text-[10px] mt-0.5 font-mono" data-lf-plugin-api-version={PLUGIN_API_VERSION}>
            {ctx.backendApiVersion
              ? t('plugins.api_version_backend', { frontend: PLUGIN_API_VERSION, backend: ctx.backendApiVersion })
              : t('plugins.api_version', { frontend: PLUGIN_API_VERSION })}
          </p>
        </div>
        <button
          type="button"
          onClick={() => void ctx.reloadModules()}
          disabled={ctx.loading}
          title={t('plugins.reload_hint')}
          className="lf-plugin-btn shrink-0"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${ctx.loading ? 'animate-spin' : ''}`} />
          <span>{t('plugins.reload')}</span>
        </button>
      </div>

      <p className="lf-plugin-muted text-[11px]">{t('plugins.trust_note')}</p>

      <SafeModeBanner />

      {!ctx.apiCompatible && (
        <div className="lf-plugin-host-notice lf-plugin-host-notice-danger" data-lf-plugin-api-mismatch="">
          <AlertTriangle className="w-3.5 h-3.5 shrink-0 mt-0.5" />
          <div>{t('plugins.api_mismatch', { frontend: PLUGIN_API_VERSION, backend: ctx.backendApiVersion ?? '?' })}</div>
        </div>
      )}

      {ctx.modules.length === 0 ? (
        <div className="lf-plugin-card lf-plugin-muted text-xs">{t('plugins.empty')}</div>
      ) : (
        <div className="space-y-2.5">
          {ctx.modules.map((mod) => (
            <PluginErrorBoundary key={mod.folder} moduleFolder={mod.folder} where="module card" report={ctx.reportError}>
              <ModuleCard mod={mod} />
            </PluginErrorBoundary>
          ))}
        </div>
      )}

      {hostErrors.length > 0 && (
        <div className="lf-plugin-host-notice lf-plugin-host-notice-danger">
          <XCircle className="w-3.5 h-3.5 shrink-0 mt-0.5" />
          <ul className="lf-plugin-host-mono min-w-0">
            {hostErrors.map((e, i) => (
              <li key={`${e.at}-${i}`} className="break-all">
                {e.where}: {e.message}
              </li>
            ))}
          </ul>
        </div>
      )}

      {ctx.settingsSections.map((sec) => (
        <PluginErrorBoundary key={sec.id} moduleFolder={sec.moduleFolder} where={`settings section '${sec.id}'`} report={ctx.reportError} resetKey={sec}>
          <SettingsSectionMount section={sec} />
        </PluginErrorBoundary>
      ))}
    </div>
  );
}

function SettingsSectionMount({ section }: { section: PluginSettingsSection }) {
  const ctx = usePluginHost();
  const owner = section.moduleFolder || '';
  const api = ctx ? ctx.apiFor(owner) : null;
  const render = section.render;
  const mount = useCallback((node: HTMLElement) => (render && api ? render(node, api) : undefined), [render, api]);
  if (!ctx) return null;
  return (
    <div className="lf-plugin-card space-y-2.5" data-lf-plugin-id={section.id} data-lf-plugin-module={owner}>
      <div>
        <div className="text-xs font-bold">{section.title}</div>
        {section.description && <div className="lf-plugin-muted text-[11px]">{section.description}</div>}
      </div>
      {render ? (
        <DomMount mount={mount} owner={owner} where={`settings section '${section.id}' render`} report={ctx.reportError} />
      ) : section.panelUrl ? (
        <PluginFrame
          url={section.panelUrl}
          title={section.title}
          className="w-full h-80 border-0 rounded-lg"
          style={{ background: 'var(--lf-plugin-bg)' }}
        />
      ) : null}
    </div>
  );
}
