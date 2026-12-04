/** The single active module modal: open / close with owner checks, and the modal a top bar action opens. */
import { useCallback, useState } from 'react';
import { normalizeModalSpec } from './normalize';
import type { PluginModalSpec, PluginTopBarAction } from './types';

/** The modal a top bar action opens when it has `renderModal` or `panelUrl` (and no `onClick`). */
export function modalForAction(action: PluginTopBarAction): PluginModalSpec | null {
  if (!action.renderModal && !action.panelUrl) return null;
  return {
    id: action.id,
    title: action.label,
    subtitle: action.subtitle,
    icon: action.icon,
    accent: action.accent,
    maxWidth: action.maxWidth,
    panelUrl: action.panelUrl,
    moduleFolder: action.moduleFolder || '',
    render: action.renderModal,
  };
}

export function useModalState() {
  const [activeModal, setActiveModal] = useState<PluginModalSpec | null>(null);

  const openModalFor = useCallback((owner: string, raw: unknown) => {
    const spec = normalizeModalSpec(raw, owner);
    if (spec) setActiveModal(spec);
  }, []);

  /** A module may close only its own modal; the host may close any. */
  const closeModalFor = useCallback((owner: string) => {
    setActiveModal((prev) => (prev && (owner === '' || (prev.moduleFolder ?? '') === owner) ? null : prev));
  }, []);

  return { activeModal, setActiveModal, openModalFor, closeModalFor };
}
