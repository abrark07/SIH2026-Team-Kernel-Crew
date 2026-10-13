/**
 * Null-safe formatters.
 *
 * Live API responses legitimately carry nulls (population has no data
 * source yet; brightness is absent on some events). Calling
 * `.toLocaleString()` on those is what used to white-screen the
 * dashboard the moment real data arrived, so every display path goes
 * through here.
 */

const DASH = "—";

export function num(value, { digits = 0, suffix = "" } = {}) {
  if (value === null || value === undefined || Number.isNaN(value)) return DASH;
  return `${Number(value).toFixed(digits)}${suffix}`;
}

export function count(value) {
  if (value === null || value === undefined || Number.isNaN(value)) return DASH;
  return Number(value).toLocaleString();
}

export function percent(value) {
  if (value === null || value === undefined || Number.isNaN(value)) return DASH;
  return `${Math.round(value)}%`;
}

export function km(value) {
  if (value === null || value === undefined || Number.isNaN(value)) return DASH;
  return value < 1 ? `${(value * 1000).toFixed(0)} m` : `${value.toFixed(2)} km`;
}

export function coords(lat, lng) {
  if (lat === null || lng === null) return DASH;
  const ns = lat >= 0 ? "N" : "S";
  const ew = lng >= 0 ? "E" : "W";
  return `${Math.abs(lat).toFixed(3)}°${ns}, ${Math.abs(lng).toFixed(3)}°${ew}`;
}

export { DASH };
