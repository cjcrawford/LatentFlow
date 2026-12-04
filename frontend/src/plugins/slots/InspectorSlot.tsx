/** Inspector slot: module panels attached to the selected node, matched by node type. */
import { useCallback, useMemo, useRef } from 'react';
import { usePluginHost } from '../context';
import { DomMount, PluginErrorBoundary, PluginFrame } from '../PluginBoundary';
import type { PluginInspectorContext, PluginInspectorPanel } from '../types';
import { sanitizePanelUrl } from '../urls';

/** NodeInspector lifecycle slot: allows custom modules to attach contextual actions/widgets to specific node types. */
export function PluginInspectorSlot({ nodeType, nodeId, params, onParamChange }: PluginInspectorContext) {
  const ctx = usePluginHost();
  const matching = useMemo(
    () => (ctx?.inspectorPanels ?? []).filter((p) => p.nodeTypes.includes('*') || p.nodeTypes.includes(nodeType)),
    [ctx?.inspectorPanels, nodeType],
  );

  if (!ctx) return null;
  if (matching.length === 0) return <div data-lf-plugin-slot="inspector" hidden />;

  return (
    <div className="space-y-2.5 pt-2 border-t" style={{ borderColor: 'var(--lf-plugin-border)' }} data-lf-plugin-slot="inspector">
      {matching.map((panel) => (
        <PluginErrorBoundary
          key={panel.id}
          moduleFolder={panel.moduleFolder}
          where={`inspector panel '${panel.id}'`}
          report={ctx.reportError}
          resetKey={`${nodeId}|${nodeType}`}
        >
          <InspectorPanelMount panel={panel} inspectorCtx={{ nodeType, nodeId, params, onParamChange }} />
        </PluginErrorBoundary>
      ))}
    </div>
  );
}

/** Declarative inspector panels receive the node as query parameters (`node_type`, `node_id`). */
function inspectorFrameUrl(panelUrl: string, nodeType: string, nodeId: string): string | undefined {
  const safe = sanitizePanelUrl(panelUrl);
  if (!safe) return undefined;
  try {
    const url = new URL(safe, window.location.origin);
    url.searchParams.set('node_type', nodeType);
    url.searchParams.set('node_id', nodeId);
    return url.origin === window.location.origin ? `${url.pathname}${url.search}${url.hash}` : url.href;
  } catch {
    return undefined;
  }
}

function InspectorPanelMount({ panel, inspectorCtx }: { panel: PluginInspectorPanel; inspectorCtx: PluginInspectorContext }) {
  const ctx = usePluginHost();
  const owner = panel.moduleFolder || '';
  const api = ctx ? ctx.apiFor(owner) : null;
  const ctxRef = useRef(inspectorCtx);
  ctxRef.current = inspectorCtx;
  const { nodeId, nodeType } = inspectorCtx;
  const render = panel.render;

  const mount = useCallback(
    (node: HTMLElement) => (render && api ? render(node, ctxRef.current, api) : undefined),
    // nodeId / nodeType re-mount the panel when the selection changes (params are read via ctxRef).
    [render, api, nodeId, nodeType], // eslint-disable-line react-hooks/exhaustive-deps
  );

  if (!ctx) return null;
  const frameUrl = !render && panel.panelUrl ? inspectorFrameUrl(panel.panelUrl, nodeType, nodeId) : undefined;

  return (
    <div className="space-y-1.5" data-lf-plugin-id={panel.id} data-lf-plugin-module={owner}>
      {panel.title && <div className="lf-plugin-label">{panel.title}</div>}
      {render ? (
        <DomMount mount={mount} owner={owner} where={`inspector panel '${panel.id}' render`} report={ctx.reportError} />
      ) : frameUrl ? (
        <PluginFrame
          url={frameUrl}
          title={panel.title || panel.id}
          className="w-full h-64 border-0 rounded-lg"
          style={{ background: 'var(--lf-plugin-bg)' }}
        />
      ) : null}
    </div>
  );
}
