/**
 * Classification = WHAT the thermal source is.
 * Kept strictly separate from behaviour status (HOW it is behaving) --
 * the earlier UI used "Anomaly" for both axes, which conflated a source
 * type with a deviation level.
 */
export const classStyle = {
  "Industrial": {
    color: "#0F6B6E",
    label: "Industrial Source",
    description: "Thermal source attributable to industrial activity",
  },
  "Natural Fire": {
    color: "#D64545",
    label: "Natural Fire",
    description: "Spreading burn front with no industrial infrastructure nearby",
  },
  "Uncertain": {
    color: "#D9A521",
    label: "Uncertain",
    description: "Insufficient evidence for a confident classification",
  },
};

export const CLASSIFICATIONS = Object.keys(classStyle);

const FALLBACK = { color: "#9CA3AF", label: "Unknown", description: "" };

/** Never throws on an unexpected or missing classification. */
export function classStyleOf(classification) {
  return classStyle[classification] ?? FALLBACK;
}
