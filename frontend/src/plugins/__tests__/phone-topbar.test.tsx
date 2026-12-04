/**
 * (h) Phone layout: under 768 px the TopBar hides its centre group (where the inline top bar slot
 * lives) and offers an overflow menu instead. Module top bar actions must be reachable there, as
 * menu entries carrying the same slot / id anchors and running the same action.
 *
 * The real TopBar is rendered. Its phone switch is CSS (`hidden md:flex` / `md:hidden`), which
 * jsdom does not apply, so the test asserts which container each part sits in. matchMedia is
 * stubbed to a phone viewport the way lib/useMediaQuery reads it, so anything in the tree that
 * asks for PHONE_QUERY sees a phone.
 */
import { act, fireEvent, render, waitFor } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { TopBar } from '../../components/TopBar';
import { PHONE_QUERY } from '../../lib/useMediaQuery';
import { PluginHostProvider, PluginModalHost, usePluginHost } from '../PluginHost';
import type { LatentFlowPluginAPI } from '../types';
import { moduleRecord, payload, setModuleHooks, stubBackend, waitForLoad } from './harness';

function stubPhoneViewport() {
  vi.stubGlobal(
    'matchMedia',
    vi.fn((query: string) => ({
      matches: query === PHONE_QUERY,
      media: query,
      onchange: null,
      addEventListener: () => {},
      removeEventListener: () => {},
      addListener: () => {},
      removeListener: () => {},
      dispatchEvent: () => false,
    })),
  );
}

const noop = () => {};

function topBarProps() {
  return {
    activeWorkflowName: 'test',
    onOpenTemplates: noop,
    onOpenIntegrations: noop,
    onOpenSettings: noop,
    onOpenSummary: noop,
    onOpenFileManager: noop,
    onOpenSavedWorkflows: noop,
    systemStats: null,
    queueJobs: [],
    pendingQueue: [],
    runHistory: [],
    dbInfo: null,
    onQueueCurrentTab: noop,
    onCancelPending: noop,
    onFocusTab: noop,
    onStopJob: noop,
    onClearFinishedJobs: noop,
    onDeleteHistoryRun: noop,
    onRestoreHistoryRun: noop,
    isRunning: false,
    allCollapsed: false,
    onToggleCollapseAll: noop,
    onAddNote: noop,
    onNewCanvas: noop,
    onImportJson: noop,
    onExportJson: noop,
    onValidate: noop,
    onStart: noop,
    onStop: noop,
  };
}

async function renderPhoneTopBar(count: number) {
  stubPhoneViewport();
  const spies: Record<string, ReturnType<typeof vi.fn>> = {};
  setModuleHooks({
    fx_phone: (api: LatentFlowPluginAPI) => {
      for (let i = 1; i <= count; i++) {
        const id = `fx_phone.act${i}`;
        spies[id] = vi.fn();
        api.registerTopBarAction({ id, label: `Phone action ${i}`, icon: 'cpu', accent: '#f97316', onClick: spies[id] });
      }
      api.registerTopBarAction({
        id: 'fx_phone.dialog',
        label: 'Phone dialog',
        renderModal: (el: HTMLElement) => void el.appendChild(document.createTextNode('phone modal body')),
      });
    },
  });
  const body = payload([moduleRecord('fx_phone')]);
  stubBackend(body);
  const ref: { current: ReturnType<typeof usePluginHost> } = { current: null };
  function Probe() {
    ref.current = usePluginHost();
    return null;
  }
  render(
    <PluginHostProvider enabled>
      <Probe />
      <TopBar {...topBarProps()} />
      <PluginModalHost />
    </PluginHostProvider>,
  );
  await waitForLoad(() => ref.current, 1);
  const more = document.querySelector<HTMLButtonElement>('button[aria-expanded]');
  expect(more, 'TopBar must render its overflow ("more") button').not.toBeNull();
  return { spies, more: more! };
}

function menu(): HTMLElement | null {
  return document.querySelector<HTMLElement>('[role="menu"]');
}

describe('top bar slot in the phone layout', () => {
  it('lives in the group hidden under 768 px, while the overflow menu is phone-only', async () => {
    const { more } = await renderPhoneTopBar(2);
    expect(window.matchMedia(PHONE_QUERY).matches).toBe(true);
    const inline = document.querySelector<HTMLElement>('[data-lf-plugin-slot="topbar"]:not([data-lf-plugin-variant])');
    expect(inline, 'the inline slot stays mounted for desktop').not.toBeNull();
    expect(inline!.closest('.hidden.md\\:flex'), 'inline slot sits in the md-only group').not.toBeNull();
    expect(more.closest('.md\\:hidden'), 'the overflow menu is the phone-only control').not.toBeNull();
  });

  it('lists every module action as an overflow menu entry that runs the action and closes the menu', async () => {
    const { spies, more } = await renderPhoneTopBar(4);
    expect(menu()).toBeNull();
    await act(async () => fireEvent.click(more));

    const slot = menu()!.querySelector<HTMLElement>('[data-lf-plugin-slot="topbar"][data-lf-plugin-variant="menu"]');
    expect(slot, 'the overflow menu must host the top bar slot').not.toBeNull();
    const entries = Array.from(slot!.querySelectorAll<HTMLElement>('[data-lf-plugin-id]'));
    // all five, flat: no nested Plugins dropdown inside the menu even with more than three
    expect(entries.map((el) => el.getAttribute('data-lf-plugin-id'))).toEqual([
      'fx_phone.act1',
      'fx_phone.act2',
      'fx_phone.act3',
      'fx_phone.act4',
      'fx_phone.dialog',
    ]);
    for (const el of entries) {
      expect(el.getAttribute('role')).toBe('menuitem');
      expect(el.getAttribute('data-lf-plugin-module')).toBe('fx_phone');
    }
    expect(entries[2].textContent).toContain('Phone action 3');
    expect(entries[2].querySelector('svg')?.getAttribute('style') ?? '').toMatch(/color:\s*(#f97316|rgb\(249,\s*115,\s*22\))/);

    await act(async () => fireEvent.click(entries[2]));
    expect(spies['fx_phone.act3']).toHaveBeenCalledTimes(1);
    expect((spies['fx_phone.act3'].mock.calls[0][0] as LatentFlowPluginAPI).moduleFolder).toBe('fx_phone');
    expect(menu(), 'choosing an entry closes the overflow menu').toBeNull();
  });

  it('opens a module modal from an overflow menu entry', async () => {
    const { more } = await renderPhoneTopBar(1);
    await act(async () => fireEvent.click(more));
    await act(async () => fireEvent.click(menu()!.querySelector<HTMLElement>('[data-lf-plugin-id="fx_phone.dialog"]')!));
    await waitFor(() => {
      const modal = document.querySelector<HTMLElement>('[data-lf-plugin-slot="modal"]');
      expect(modal).not.toBeNull();
      expect(modal!.textContent).toContain('phone modal body');
    });
    expect(menu()).toBeNull();
  });
});
