/**
 * Behaviour status = HOW the source is behaving relative to normal,
 * derived from the Isolation Forest anomaly layer. Orthogonal to
 * classification: a refinery (Industrial) can be Normal or Abnormal.
 */
export const behaviorStyle = {
  "Normal": {
    color: "#34D399",
    label: "Normal",
    description: "Consistent with the analysed population",
  },
  "Elevated": {
    color: "#D9A521",
    label: "Elevated",
    description: "Deviating from its expected pattern",
  },
  "Abnormal": {
    color: "#B31217",
    label: "Abnormal",
    description: "Strong deviation - warrants inspection",
  },
};

export const BEHAVIOR_STATUSES = Object.keys(behaviorStyle);

const FALLBACK = { color: "#9CA3AF", label: "Unknown", description: "" };

/** Never throws on an unexpected or missing status. */
export function behaviorStyleOf(status) {
  return behaviorStyle[status] ?? FALLBACK;
}
