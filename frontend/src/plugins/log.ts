/** Console prefix and error formatting shared by every part of the plugin host. */

export const LOG_PREFIX = '[custom_modules]';

export function errorMessage(err: unknown): string {
  if (err instanceof Error) return err.message || err.name;
  try {
    return typeof err === 'string' ? err : JSON.stringify(err);
  } catch {
    return String(err);
  }
}
