export const statuses = {
  queued: { label: 'Queued' }, processing: { label: 'Processing' },
  ready: { label: 'Ready' }, review: { label: 'Needs review' }, failed: { label: 'Failed' },
};

export async function api(path, init = {}) {
  const response = await fetch('/api' + path, {
    ...init,
    headers: { 'X-LedgerLens': '1', ...(init.headers || {}) },
    credentials: 'same-origin',
  });
  const payload = await response.json().catch(() => ({}));
  if (!response.ok && !(response.status === 422 && Array.isArray(payload.rejected))) {
    throw new Error(payload.error || `Request failed (${response.status}).`);
  }
  return payload;
}

export function bytes(size) {
  if (size < 1024) return `${size} B`;
  if (size < 1048576) return `${(size / 1024).toFixed(1)} KiB`;
  return `${(size / 1048576).toFixed(1)} MiB`;
}

export function dateText(value, withTime = false) {
  const date = new Date(value);
  return new Intl.DateTimeFormat(undefined, {
    dateStyle: 'medium', ...(withTime ? { timeStyle: 'short' } : {}),
  }).format(date);
}
