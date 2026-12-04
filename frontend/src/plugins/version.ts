/** Plugin API version check between this frontend and the backend's `/api/custom-modules`. */
import { PLUGIN_API_VERSION } from './types';

function major(version: string): string {
  return version.split('.')[0]?.trim() ?? '';
}

/** `true` when the backend did not send a version (older backend) or the majors match. */
export function isApiCompatible(backendVersion: unknown): boolean {
  if (backendVersion === undefined || backendVersion === null || backendVersion === '') return true;
  return major(String(backendVersion)) === major(PLUGIN_API_VERSION);
}
