/* Formatting helpers: consistent numbers and dates across the app. */

const nf = new Intl.NumberFormat(undefined);

export function formatNumber(n) {
  return n == null ? '—' : nf.format(n);
}

export function formatBytes(n) {
  if (n == null) return '—';
  if (n >= 1e9) return `${(n / 1e9).toFixed(1)} GB`;
  if (n >= 1e6) return `${(n / 1e6).toFixed(1)} MB`;
  if (n >= 1e3) return `${Math.round(n / 1e3)} KB`;
  return `${n} B`;
}

export function formatDate(iso, opts = { month: 'short', day: 'numeric', year: 'numeric' }) {
  if (!iso) return '';
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? '' : d.toLocaleDateString(undefined, opts);
}

export function formatDateTime(iso) {
  if (!iso) return '';
  const d = new Date(iso);
  return Number.isNaN(d.getTime())
    ? ''
    : d.toLocaleString(undefined, { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' });
}

/** "just now", "5 min ago", "3 h ago", "2 days ago", else a date. */
export function formatRelative(iso, now = Date.now()) {
  if (!iso) return '';
  const t = new Date(iso).getTime();
  if (Number.isNaN(t)) return '';
  const s = Math.round((now - t) / 1000);
  if (s < 45) return 'just now';
  if (s < 3600) return `${Math.round(s / 60)} min ago`;
  if (s < 86400) return `${Math.round(s / 3600)} h ago`;
  if (s < 7 * 86400) return `${Math.round(s / 86400)} day${Math.round(s / 86400) === 1 ? '' : 's'} ago`;
  return formatDate(iso);
}

/** Signed score, e.g. +0.43 / −0.12 (true minus sign for typography). */
export function formatScore(score) {
  if (score == null) return '—';
  const v = score.toFixed(2);
  return score > 0 ? `+${v}` : score < 0 ? `−${v.slice(1)}` : v;
}

export function sentimentTone(labelOrScore) {
  if (typeof labelOrScore === 'number') {
    return labelOrScore >= 0.2 ? 'positive' : labelOrScore <= -0.2 ? 'negative' : 'neutral';
  }
  return labelOrScore || 'neutral';
}

export const capitalize = (s) => (s ? s[0].toUpperCase() + s.slice(1) : s);

/** Badge class for an answer's grounding (critic confidence) score, 0..1. */
export function groundingBadge(score) {
  if (score >= 0.8) return 'badge badge-green';
  if (score >= 0.5) return 'badge badge-yellow';
  return 'badge badge-red';
}
