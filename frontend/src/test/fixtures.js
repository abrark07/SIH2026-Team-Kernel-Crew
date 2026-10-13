import { vi } from "vitest";

/**
 * API-shaped fixtures.
 *
 * `liveFeature` deliberately carries the nulls a real response contains:
 * population_nearby has no data source yet, and brightness/FRP can be
 * absent. Rendering these without crashing is the point.
 */

export const liveFeature = {
  type: "Feature",
  geometry: { type: "Point", coordinates: [72.8505, 21.19] },
  properties: {
    event_id: "EVT-00007",
    run_id: "RUN-0001",
    name: "Power plant - 21.190, 72.850",
    classification: "Industrial",
    base_classification: "Industrial",
    classification_confidence: 0.92,
    classification_evidence: [
      "Power plant mapped 0.16 km away (within the 5 km evidence radius)",
      "Persistent thermal signature - detected on 2 of 2 nights",
    ],
    behavior_type: "Persistent",
    behavior_status: "Abnormal",
    anomaly_score: 100.0,
    anomaly_evidence: ["Peak radiative power is 16.4x the median for this batch"],
    priority_score: 8.1,
    risk_level: "high",
    population_nearby: null,          // no raster yet - must not crash
    first_detected: "2026-03-20",
    last_detected: "2026-03-21",
    active_days: 2,
    duration_days: 2,
    detection_count: 8,
    persistence_pct: 100,
    mean_frp: 380.2,
    max_frp: 441.3,
    mean_brightness: 367.0,
    max_brightness: 371.2,
    nearest_entity_label: "Power plant",
    nearest_entity_km: 0.16,
    osm_attributed: true,
  },
};

/** The worst realistic case: almost everything null. */
export const sparseFeature = {
  type: "Feature",
  geometry: { type: "Point", coordinates: [80.1, 25.4] },
  properties: {
    event_id: "EVT-00042",
    run_id: "RUN-0001",
    name: "Unmapped thermal source - 25.400, 80.100",
    classification: "Uncertain",
    classification_confidence: 0.4,
    classification_evidence: [],
    behavior_status: "Normal",
    anomaly_score: null,
    anomaly_evidence: [],
    priority_score: 2.1,
    risk_level: "low",
    population_nearby: null,
    active_days: null,
    duration_days: null,
    detection_count: null,
    persistence_pct: null,
    mean_frp: null,
    max_frp: null,
    max_brightness: null,
    nearest_entity_label: null,
    nearest_entity_km: null,
    osm_attributed: false,
  },
};

export const featureCollection = {
  type: "FeatureCollection",
  run_id: "RUN-0001",
  features: [liveFeature, sparseFeature],
};

export const summary = {
  total_detections: 136,
  total_events: 2,
  industrial_events: 1,
  natural_fire_events: 0,
  uncertain_events: 1,
  high_risk_events: 1,
  abnormal_behavior_events: 1,
  elevated_behavior_events: 0,
  average_confidence: 0.66,
  latest_run_id: "RUN-0001",
  has_data: true,
};

export const emptySummary = { ...summary, total_events: 0, has_data: false };

/** Install a fetch stub that answers the GeoSentinel endpoints. */
export function stubFetch({ events = featureCollection, dashboard = summary } = {}) {
  return vi.fn(async (url) => {
    const path = String(url);
    const body = path.includes("/dashboard/summary")
      ? dashboard
      : path.includes("/events/")
        ? null
        : path.includes("/events")
          ? events
          : {};
    if (body === null) {
      return { ok: false, status: 404, json: async () => ({ detail: "not found" }) };
    }
    return { ok: true, status: 200, json: async () => body };
  });
}
