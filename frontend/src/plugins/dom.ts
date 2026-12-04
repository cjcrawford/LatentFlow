/** DOM builder behind `api.h`: plain elements, no React, listeners optionally wrapped for isolation. */
import type { HyperscriptChild } from './types';

export type ListenerWrapper = (fn: (this: unknown, ev: Event) => unknown) => EventListener;

export function createDomElement(
  wrapListener: ListenerWrapper | null,
  tag: string,
  props?: Record<string, unknown> | null,
  ...children: HyperscriptChild[]
): HTMLElement {
  const el = document.createElement(tag);
  if (props) {
    for (const [k, v] of Object.entries(props)) {
      if (v === undefined || v === null || v === false) continue;
      if (k === 'className' || k === 'class') {
        el.className = String(v);
      } else if (k === 'style' && typeof v === 'object') {
        Object.assign(el.style, v);
      } else if (k === 'dataset' && typeof v === 'object') {
        Object.assign(el.dataset, v as Record<string, string>);
      } else if (k.startsWith('on') && typeof v === 'function') {
        const fn = v as (this: unknown, ev: Event) => unknown;
        el.addEventListener(k.slice(2).toLowerCase(), wrapListener ? wrapListener(fn) : (fn as EventListener));
      } else if (k in el && typeof v === 'boolean') {
        (el as unknown as Record<string, unknown>)[k] = v;
      } else if (k === 'value' && (tag === 'input' || tag === 'textarea' || tag === 'select')) {
        (el as HTMLInputElement).value = String(v);
      } else {
        el.setAttribute(k, v === true ? '' : String(v));
      }
    }
  }
  const append = (child: HyperscriptChild) => {
    if (child === null || child === undefined || typeof child === 'boolean') return;
    if (Array.isArray(child)) {
      child.forEach(append);
    } else if (child instanceof Node) {
      el.appendChild(child);
    } else {
      el.appendChild(document.createTextNode(String(child)));
    }
  };
  children.forEach(append);
  return el;
}
