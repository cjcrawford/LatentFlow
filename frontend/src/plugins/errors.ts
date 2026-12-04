/**
 * Failure isolation: per-module runtime error log and `safeCall`, the wrapper every module
 * callback goes through so a throw or a rejected promise is reported instead of propagated.
 */
import { useCallback, useState } from 'react';
import { LOG_PREFIX, errorMessage } from './log';
import type { PluginErrorReporter } from './PluginBoundary';
import type { PluginRuntimeError } from './types';

const MAX_ERRORS_PER_MODULE = 10;

export type SafeCall = <A extends unknown[]>(owner: string, where: string, fn: (...args: A) => unknown, ...args: A) => unknown;

export function isThenable(value: unknown): value is Promise<unknown> {
  return Boolean(value) && typeof (value as { then?: unknown }).then === 'function';
}

export function useModuleErrors() {
  const [runtimeErrors, setRuntimeErrors] = useState<Record<string, PluginRuntimeError[]>>({});

  const reportError = useCallback<PluginErrorReporter>((moduleFolder, where, err) => {
    const message = errorMessage(err);
    console.error(`${LOG_PREFIX} ${moduleFolder || 'host'}: ${where} failed:`, err);
    const key = moduleFolder || '';
    setRuntimeErrors((prev) => ({
      ...prev,
      [key]: [...(prev[key] ?? []), { where, message, at: Date.now() }].slice(-MAX_ERRORS_PER_MODULE),
    }));
  }, []);

  /** Calls a module callback; a throw or a rejected promise is reported, never propagated. */
  const safeCall = useCallback<SafeCall>(
    (owner, where, fn, ...args) => {
      try {
        const result = fn(...args);
        if (isThenable(result)) result.then(undefined, (err) => reportError(owner, where, err));
        return result;
      } catch (err) {
        reportError(owner, where, err);
        return undefined;
      }
    },
    [reportError],
  );

  const clearErrors = useCallback(() => setRuntimeErrors({}), []);

  return { runtimeErrors, reportError, safeCall, clearErrors };
}
