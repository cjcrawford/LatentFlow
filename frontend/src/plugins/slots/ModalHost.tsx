/** Modal slot: the global portal for module dialogs (DOM renderers or sandboxed panel iframes). */
import { X } from 'lucide-react';
import { useCallback, useEffect } from 'react';
import { createPortal } from 'react-dom';
import { useI18n } from '../../i18n';
import { usePluginHost } from '../context';
import { DomMount, PluginErrorBoundary, PluginFrame } from '../PluginBoundary';
import { accentWithAlpha } from '../theme';
import { PluginIcon } from './PluginIcon';

/** Global modal portal for custom module dialogs (supports both DOM renderers and iframe panelUrls). */
export function PluginModalHost() {
  const ctx = usePluginHost();
  const { t } = useI18n();
  const modal = ctx?.activeModal ?? null;
  const api = ctx ? ctx.apiFor(modal?.moduleFolder) : null;
  const close = useCallback(() => ctx?.api.closeModal(), [ctx]);

  useEffect(() => {
    if (!modal) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') close();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [modal, close]);

  const render = modal?.render;
  const mount = useCallback(
    (node: HTMLElement) => (render && api ? render(node, api) : undefined),
    [render, api],
  );

  if (!modal || !ctx) return null;
  const owner = modal.moduleFolder || '';

  return createPortal(
    <div
      onClick={close}
      data-lf-plugin-slot="modal"
      className="fixed inset-0 z-[75] bg-black/75 backdrop-blur-sm flex items-center justify-center p-4 sm:p-6"
      role="dialog"
      aria-modal="true"
      aria-label={modal.title}
    >
      <div
        onClick={(e) => e.stopPropagation()}
        data-lf-plugin-id={modal.id}
        data-lf-plugin-module={owner}
        style={{ maxWidth: modal.maxWidth || '1040px' }}
        className="lf-plugin-host-modal w-full max-h-[88vh] shadow-2xl flex flex-col overflow-hidden text-xs"
      >
        <div className="lf-plugin-host-modal-header px-5 py-3.5 flex items-center justify-between gap-3 shrink-0">
          <div className="flex items-center gap-2.5 min-w-0">
            <div
              style={{
                backgroundColor: accentWithAlpha(modal.accent, '22'),
                borderColor: accentWithAlpha(modal.accent, '55'),
                color: accentWithAlpha(modal.accent, ''),
              }}
              className="w-8 h-8 rounded-xl border flex items-center justify-center shrink-0"
            >
              <PluginIcon name={modal.icon} className="w-4 h-4" />
            </div>
            <div className="min-w-0">
              <h2 className="text-sm font-bold truncate">{modal.title}</h2>
              {modal.subtitle && <p className="lf-plugin-muted text-[11px] truncate">{modal.subtitle}</p>}
            </div>
          </div>
          <button
            type="button"
            aria-label={t('common.close')}
            onClick={close}
            className="lf-plugin-host-icon-btn p-1.5 rounded-lg cursor-pointer"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="flex-1 min-h-0 overflow-y-auto">
          <PluginErrorBoundary moduleFolder={owner} where={`modal '${modal.id}'`} report={ctx.reportError} resetKey={modal}>
            {modal.render ? (
              <DomMount mount={mount} owner={owner} where={`modal '${modal.id}' render`} report={ctx.reportError} className="p-5" />
            ) : modal.panelUrl ? (
              <PluginFrame
                url={modal.panelUrl}
                title={modal.title}
                className="w-full h-[74vh] border-0"
                style={{ background: 'var(--lf-plugin-surface)' }}
              />
            ) : null}
          </PluginErrorBoundary>
        </div>
      </div>
    </div>,
    document.body,
  );
}
