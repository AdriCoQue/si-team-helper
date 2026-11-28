export const DAY = 864e5;
export const pc = (v) => Math.round(v * 100) + '%';
export const toDate = (iso) => new Date(iso + 'T12:00:00');
export const fmtDate = (d) => d.toLocaleDateString('es-MX', { day: '2-digit', month: 'short' });
export const fmt = (iso) => fmtDate(toDate(iso));
