const compact = new Intl.NumberFormat("en", { notation: "compact", maximumFractionDigits: 1 });

export function num(value, digits = 2) {
  if (value === null || value === undefined || value === "") return "–";
  if (typeof value !== "number") return String(value);
  const size = Math.abs(value);
  if (size !== 0 && size < 0.001) return value.toExponential(1);
  return value.toLocaleString("en", { maximumFractionDigits: size < 1 ? Math.max(digits, 3) : digits });
}
export const short = (value) => (value === null || value === undefined ? "–" : Math.abs(value) < 10000 ? num(value, 1) : compact.format(value));
export const pct = (value, digits = 1) => (value === null || value === undefined ? "–" : `${value.toFixed(digits)}%`);
export const share = (value, digits = 1) => (value === null || value === undefined ? "–" : pct(100 * value, digits));
export const score = (value) => (value === null || value === undefined ? "–" : value.toFixed(1));
export const plural = (n, word, many = `${word}s`) => `${num(n)} ${n === 1 ? word : many}`;
export const cell = (value) => (typeof value === "boolean" ? String(value) : typeof value === "number"
  ? value.toLocaleString("en", { maximumFractionDigits: 6, useGrouping: false }) : value);
export const pValue = (p) => (p < 0.001 ? "< 0.001" : p.toFixed(3));

const axis = new Intl.NumberFormat("en", { notation: "compact", maximumSignificantDigits: 3 });
/** Axis labels: three digits, so neighbouring ticks stay distinct. */
export const tick = (value) => (Math.abs(value) < 10000 ? num(value, 1) : axis.format(value));
/** "repair.approved" as words. */
export const eventName = (action) => { const words = action.replace(/[._]/g, " "); return words[0].toUpperCase() + words.slice(1); };

export function bytes(n) {
  if (n < 1024) return `${n} B`;
  return n < 1024 ** 2 ? `${(n / 1024).toFixed(1)} KB` : `${(n / 1024 ** 2).toFixed(1)} MB`;
}
export const date = (iso) => new Date(iso).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
export const dateTime = (iso) => (iso ? new Date(iso).toLocaleString("en-GB", { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" }) : "–");
export function ago(iso) {
  const seconds = Math.max(0, (Date.now() - new Date(iso)) / 1000);
  if (seconds < 60) return "just now";
  if (seconds < 3600) return `${Math.floor(seconds / 60)} min ago`;
  if (seconds < 86400) return `${Math.floor(seconds / 3600)} h ago`;
  return new Date(iso).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
}
