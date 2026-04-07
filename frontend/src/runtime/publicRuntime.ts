export function isLocalPublicRuntimeEnabled(): boolean {
  return String(import.meta.env.VITE_LOCAL_PUBLIC_RUNTIME || '').toLowerCase() === 'true';
}
