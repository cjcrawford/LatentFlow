/** Declarative UI specs from the backend (`ui_extensions`): data only, mapped onto the registries. */
import { LOG_PREFIX } from './log';
import type { Registrar } from './registries';
import type { UIExtensionWire } from './types';

export function registerDeclarative(ext: UIExtensionWire, registrar: Registrar): void {
  if (!ext || typeof ext !== 'object') return;
  const owner = typeof ext.module_folder === 'string' ? ext.module_folder : '';
  const slot = ext.slot || 'topbar';
  // script_url is ignored on purpose: web/index.js is the single script entry of a module.
  if (slot === 'topbar') {
    registrar.addTopBarAction(owner, {
      id: ext.id,
      label: ext.title,
      subtitle: ext.subtitle,
      icon: ext.icon,
      accent: ext.accent,
      maxWidth: ext.max_width,
      panelUrl: ext.panel_url,
    });
  } else if (slot === 'settings') {
    registrar.addSettingsSection(owner, { id: ext.id, title: ext.title, description: ext.subtitle, panelUrl: ext.panel_url });
  } else if (slot === 'inspector') {
    registrar.addInspectorPanel(owner, { id: ext.id, title: ext.title, nodeTypes: ext.node_types, panelUrl: ext.panel_url });
  } else {
    console.warn(`${LOG_PREFIX} ${owner || 'host'}: unknown UI slot '${String(slot)}' for '${String(ext.id)}'.`);
  }
}
