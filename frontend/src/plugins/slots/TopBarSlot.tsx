/**
 * Top bar slot. `variant="bar"` (default): up to 3 module buttons inline, more collapse into a
 * Plugins dropdown. `variant="menu"`: one entry per action, for the phone layout's overflow menu
 * (the inline bar is hidden under 768 px).
 */
import { ChevronDown, Puzzle } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { useI18n } from '../../i18n';
import { usePluginHost } from '../context';
import { PluginErrorBoundary } from '../PluginBoundary';
import { accentWithAlpha } from '../theme';
import { PluginIcon } from './PluginIcon';

export interface PluginTopBarSlotProps {
  variant?: 'bar' | 'menu';
  /** Menu variant: called before an entry runs its action (e.g. to close the host menu). */
  onSelect?: () => void;
}

/** TopBar lifecycle slot: renders up to 3 distinct module buttons, or collapses into a Plugins dropdown when >3. */
export function PluginTopBarSlot({ variant = 'bar', onSelect }: PluginTopBarSlotProps = {}) {
  const ctx = usePluginHost();
  if (!ctx) return null;
  return (
    <div data-lf-plugin-slot="topbar" data-lf-plugin-variant={variant === 'menu' ? 'menu' : undefined} style={{ display: 'contents' }}>
      <PluginErrorBoundary where="top bar slot" report={ctx.reportError} resetKey={ctx.topBarActions}>
        {variant === 'menu' ? <TopBarMenuEntries onSelect={onSelect} /> : <TopBarSlotInner />}
      </PluginErrorBoundary>
    </div>
  );
}

/** Entries styled like the TopBar overflow menu items they sit next to. */
function TopBarMenuEntries({ onSelect }: { onSelect?: () => void }) {
  const ctx = usePluginHost();
  if (!ctx || ctx.topBarActions.length === 0) return null;
  return (
    <>
      <div role="separator" className="my-1 border-t border-slate-800" />
      {ctx.topBarActions.map((action) => (
        <button
          key={action.id}
          type="button"
          role="menuitem"
          data-lf-plugin-id={action.id}
          data-lf-plugin-module={action.moduleFolder || ''}
          title={action.subtitle || action.label}
          onClick={() => {
            onSelect?.();
            ctx.triggerAction(action);
          }}
          className="flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-left text-slate-200 hover:bg-slate-800"
        >
          <PluginIcon name={action.icon} className="w-4 h-4 shrink-0" style={{ color: accentWithAlpha(action.accent, '') }} />
          <span className="truncate">{action.label}</span>
        </button>
      ))}
    </>
  );
}

function TopBarSlotInner() {
  const ctx = usePluginHost();
  const { t } = useI18n();
  const [menuOpen, setMenuOpen] = useState(false);
  const menuRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!menuOpen) return;
    const onDocClick = (e: MouseEvent) => {
      if (menuRef.current && !menuRef.current.contains(e.target as Node)) {
        setMenuOpen(false);
      }
    };
    document.addEventListener('mousedown', onDocClick);
    return () => document.removeEventListener('mousedown', onDocClick);
  }, [menuOpen]);

  if (!ctx || ctx.topBarActions.length === 0) return null;

  if (ctx.topBarActions.length <= 3) {
    return (
      <>
        {ctx.topBarActions.map((action) => (
          <button
            key={action.id}
            type="button"
            data-lf-plugin-id={action.id}
            data-lf-plugin-module={action.moduleFolder || ''}
            onClick={() => ctx.triggerAction(action)}
            title={action.subtitle || action.label}
            style={{ borderColor: accentWithAlpha(action.accent, '55') }}
            className="lf-plugin-host-topbar-btn flex items-center gap-1.5 px-2.5 py-1.5 rounded-xl border text-xs font-medium transition-all cursor-pointer min-w-0 shrink-0"
          >
            <PluginIcon name={action.icon} className="w-3.5 h-3.5 shrink-0" style={{ color: accentWithAlpha(action.accent, '') }} />
            <span className="hidden lg:inline-block truncate min-w-0">{action.label}</span>
          </button>
        ))}
      </>
    );
  }

  return (
    <div ref={menuRef} className="relative shrink-0">
      <button
        type="button"
        onClick={() => setMenuOpen((v) => !v)}
        className="lf-plugin-host-topbar-btn flex items-center gap-1.5 px-2.5 py-1.5 rounded-xl border text-xs font-medium transition-all cursor-pointer"
      >
        <Puzzle className="w-3.5 h-3.5 shrink-0" style={{ color: 'var(--lf-plugin-accent)' }} />
        <span className="hidden lg:inline">{t('topbar.plugins')}</span>
        <span className="lf-plugin-host-badge">{ctx.topBarActions.length}</span>
        <ChevronDown className="w-3 h-3 lf-plugin-muted" />
      </button>
      {menuOpen && (
        <div className="lf-plugin-host-menu absolute right-0 mt-1.5 w-64 p-1.5 z-50 space-y-1">
          {ctx.topBarActions.map((action) => (
            <button
              key={action.id}
              type="button"
              data-lf-plugin-id={action.id}
              data-lf-plugin-module={action.moduleFolder || ''}
              onClick={() => {
                setMenuOpen(false);
                ctx.triggerAction(action);
              }}
              className="lf-plugin-host-menu-item w-full flex items-center gap-2.5 px-2.5 py-2 text-left cursor-pointer"
            >
              <PluginIcon name={action.icon} className="w-4 h-4 shrink-0" style={{ color: accentWithAlpha(action.accent, '') }} />
              <div className="min-w-0 flex-1">
                <div className="text-xs font-semibold truncate">{action.label}</div>
                {action.subtitle && <div className="lf-plugin-muted text-[10px] truncate">{action.subtitle}</div>}
              </div>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
