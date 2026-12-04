/** Settings -> Plugins: one card per discovered module (status, actions, warnings, errors, counts). */
import { AlertTriangle, CheckCircle2, ExternalLink, MinusCircle, XCircle } from 'lucide-react';
import { useI18n } from '../../i18n';
import { usePluginHost } from '../context';
import type { PluginWebState } from '../loader';
import type { CustomModuleRecord } from '../types';

function useStatusLabel() {
  const { t } = useI18n();
  return (status: string) => {
    const key = `plugins.status.${status}`;
    const label = t(key);
    return label === key ? status : label;
  };
}

function StatusBadge({ status }: { status: string }) {
  const label = useStatusLabel();
  const tone =
    status === 'loaded' ? 'ok' : status === 'missing_dependency' || status === 'incompatible' ? 'warn' : status === 'disabled' ? 'off' : 'danger';
  const Icon = tone === 'ok' ? CheckCircle2 : tone === 'warn' ? AlertTriangle : tone === 'off' ? MinusCircle : XCircle;
  return (
    <span className={`lf-plugin-host-status lf-plugin-host-status-${tone}`} data-lf-plugin-status={status}>
      <Icon className="w-3 h-3" />
      <span>{label(status)}</span>
    </span>
  );
}

const WEB_STATE_KEY: Record<PluginWebState, string> = {
  active: 'plugins.ui_active',
  safe_mode: 'plugins.ui_safe_mode',
  api_mismatch: 'plugins.ui_api_mismatch',
  invalid_entry: 'plugins.ui_invalid_entry',
  failed: 'plugins.ui_failed',
};

function stringList(value: unknown): string[] {
  return Array.isArray(value) ? value.filter((d): d is string => typeof d === 'string') : [];
}

/** pyproject + requirements.txt lines from `declared_dependencies`; legacy `dependencies` as fallback. */
function declaredDependencies(mod: CustomModuleRecord): string[] {
  const declared = mod.declared_dependencies;
  const lists =
    declared && typeof declared === 'object'
      ? [...stringList(declared.pyproject), ...stringList(declared.requirements_txt)]
      : [];
  return Array.from(new Set(lists.length ? lists : stringList(mod.dependencies)));
}

export function ModuleCard({ mod }: { mod: CustomModuleRecord }) {
  const ctx = usePluginHost();
  const { t } = useI18n();
  if (!ctx) return null;
  const actions = ctx.topBarActions.filter((a) => a.moduleFolder === mod.folder);
  const warnings = Array.isArray(mod.warnings) ? mod.warnings.filter((w) => typeof w === 'string') : [];
  const deps = declaredDependencies(mod);
  const errors = ctx.runtimeErrors[mod.folder] ?? [];
  const webState = ctx.webStates[mod.folder];
  const status = typeof mod.status === 'string' ? mod.status : 'error';

  return (
    <div className="lf-plugin-card space-y-2" data-lf-plugin-module={mod.folder}>
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <div className="flex items-center gap-2 flex-wrap">
            <span className="text-xs font-bold">{String(mod.name ?? mod.folder)}</span>
            <span className="lf-plugin-code">v{String(mod.version ?? '')}</span>
            <span className="lf-plugin-muted text-[10px] font-mono">custom_modules/{mod.folder}</span>
          </div>
          {mod.description && <p className="lf-plugin-muted text-[11px] mt-1 leading-relaxed">{String(mod.description)}</p>}
        </div>

        <div className="flex items-center gap-2 shrink-0 flex-wrap">
          <StatusBadge status={status} />
          {actions.map((act) => (
            <button
              key={act.id}
              type="button"
              data-lf-plugin-id={act.id}
              data-lf-plugin-module={mod.folder}
              onClick={() => ctx.triggerAction(act)}
              className="lf-plugin-btn"
            >
              <ExternalLink className="w-3 h-3" />
              <span>{act.label}</span>
            </button>
          ))}
        </div>
      </div>

      {mod.error && <div className="lf-plugin-host-notice lf-plugin-host-notice-danger lf-plugin-host-mono break-all">{String(mod.error)}</div>}

      {warnings.length > 0 && (
        <div className="lf-plugin-host-notice lf-plugin-host-notice-warn">
          <AlertTriangle className="w-3.5 h-3.5 shrink-0 mt-0.5" />
          <div className="min-w-0">
            <div className="font-semibold">{t('plugins.warnings')}</div>
            <ul className="list-disc pl-4">
              {warnings.map((w, i) => (
                <li key={i} className="break-words">
                  {w}
                </li>
              ))}
            </ul>
          </div>
        </div>
      )}

      {errors.length > 0 && (
        <div className="lf-plugin-host-notice lf-plugin-host-notice-danger" data-lf-plugin-runtime-errors={errors.length}>
          <XCircle className="w-3.5 h-3.5 shrink-0 mt-0.5" />
          <div className="min-w-0">
            <div className="font-semibold">{t('plugins.runtime_errors')}</div>
            <ul className="lf-plugin-host-mono">
              {errors.map((e, i) => (
                <li key={`${e.at}-${i}`} className="break-all">
                  {e.where}: {e.message}
                </li>
              ))}
            </ul>
          </div>
        </div>
      )}

      <div className="lf-plugin-muted flex items-center gap-x-3 gap-y-1 flex-wrap text-[10px]">
        <span>{t('plugins.assets', { count: Number(mod.assets_loaded) || 0 })}</span>
        <span>&middot;</span>
        <span>{t('plugins.locales', { count: Number(mod.locales_loaded) || 0 })}</span>
        <span>&middot;</span>
        <span>{t('plugins.templates', { count: Number(mod.templates_loaded) || 0 })}</span>
        {deps.length > 0 && (
          <>
            <span>&middot;</span>
            <span>{t('plugins.dependencies', { list: deps.join(', ') })}</span>
          </>
        )}
        {mod.web_entry && webState && (
          <>
            <span>&middot;</span>
            <span className="font-mono" style={{ color: webState === 'active' ? 'var(--lf-plugin-accent)' : 'var(--lf-plugin-danger)' }}>
              {t(WEB_STATE_KEY[webState])}
            </span>
          </>
        )}
      </div>
    </div>
  );
}
