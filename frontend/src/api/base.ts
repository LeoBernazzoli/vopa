function normalizeApiBase(raw: string): string {
  let base = (raw || '').trim();
  if (!base) return '';
  base = base.replace(/\/+$/, '');
  base = base.replace(/\/api\/v1$/i, '');
  base = base.replace(/\/api$/i, '');
  return base;
}

export function getApiBaseUrl(): string {
  const envUrl = import.meta.env.VITE_API_URL as string | undefined;
  const legacyUrl = import.meta.env.VITE_API_BASE_URL as string | undefined;
  return normalizeApiBase(envUrl || legacyUrl || '');
}

