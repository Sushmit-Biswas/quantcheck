export function isFiniteNumber(value: number | null | undefined): value is number {
  return typeof value === 'number' && Number.isFinite(value);
}

export function fmtNumber(
  value: number | null | undefined,
  decimals = 2,
  fallback = 'N/A'
): string {
  if (!isFiniteNumber(value)) return fallback;
  return value.toFixed(decimals);
}

export function fmtPercent(
  value: number | null | undefined,
  decimals = 2,
  fallback = 'N/A'
): string {
  if (!isFiniteNumber(value)) return fallback;
  return `${(value * 100).toFixed(decimals)}%`;
}

export function fmtSignedPercent(
  value: number | null | undefined,
  decimals = 2,
  fallback = 'N/A'
): string {
  if (!isFiniteNumber(value)) return fallback;
  const pct = value * 100;
  const sign = pct > 0 ? '+' : '';
  return `${sign}${pct.toFixed(decimals)}%`;
}

export function fmtCurrency(
  value: number | null | undefined,
  decimals = 2,
  fallback = 'N/A'
): string {
  if (!isFiniteNumber(value)) return fallback;
  return new Intl.NumberFormat('en-US', {
    style: 'currency',
    currency: 'USD',
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  }).format(value);
}

export function fmtCompactCurrency(
  value: number | null | undefined,
  fallback = 'N/A'
): string {
  if (!isFiniteNumber(value)) return fallback;
  return new Intl.NumberFormat('en-US', {
    style: 'currency',
    currency: 'USD',
    notation: 'compact',
    maximumFractionDigits: 1,
  }).format(value);
}

export function fmtDateShort(iso: string | null | undefined): string {
  if (!iso) return '—';
  const parsed = new Date(iso);
  if (Number.isNaN(parsed.getTime())) return iso.slice(0, 10);
  return parsed.toISOString().slice(0, 10);
}

export function fmtTimestamp(iso: string | null | undefined): string {
  if (!iso) return '—';
  const parsed = new Date(iso);
  if (Number.isNaN(parsed.getTime())) return iso;
  return parsed.toISOString().replace('T', ' ').slice(0, 19) + ' UTC';
}
