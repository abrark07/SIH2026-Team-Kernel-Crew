/**
 * GeoSentinel API client.
 *
 * `adaptFeature` is the single place the backend contract is translated
 * into the shape every view consumes. src/data/demoHotspots.js produces
 * the identical shape, so live and demo data render through exactly the
 * same code paths.
 */

import { API_BASE_URL } from "./client";

const V1 = `${API_BASE_URL}/api/v1`;

async function getJSON(path, { signal } = {}) {
  const response = await fetch(`${V1}${path}`, { signal });
  if (!response.ok) {
    throw new Error(`${path} returned ${response.status}`);
  }
  return response.json();
}

/** Backend GeoJSON Feature -> canonical UI hotspot. */
export function adaptFeature(feature) {
  const props = feature.properties ?? {};
  const [lng, lat] = feature.geometry?.coordinates ?? [null, null];

  return {
    id: props.event_id,
    name: props.name ?? props.event_id,
    region: null,                       // needs reverse geocoding; not invented
    lat,
    lng,

    classification: props.classification ?? "Uncertain",
    baseClassification: props.base_classification ?? null,
    // Backend confidence is 0-1; the UI speaks percent.
    confidence:
      props.classification_confidence != null
        ? Math.round(props.classification_confidence * 100)
        : null,
    evidence: props.classification_evidence ?? [],

    behaviorType: props.behavior_type ?? null,
    behaviorStatus: props.behavior_status ?? "Normal",
    anomalyScore: props.anomaly_score ?? null,
    anomalyEvidence: props.anomaly_evidence ?? [],

    priorityScore: props.priority_score ?? null,
    riskLevel: props.risk_level ?? null,
    population: props.population_nearby ?? null,

    firstDetected: props.first_detected ?? null,
    lastDetected: props.last_detected ?? null,
    activeDays: props.active_days ?? null,
    durationDays: props.duration_days ?? null,
    detectionCount: props.detection_count ?? null,
    persistence: props.persistence_pct ?? null,

    meanFrp: props.mean_frp ?? null,
    maxFrp: props.max_frp ?? null,
    brightness: props.max_brightness ?? null,

    diameterKm: null,
    driftKm: null,
    spreadRate: null,
    burstNeighbors: null,

    nearestEntityLabel: props.nearest_entity_label ?? null,
    nearestEntityKm: props.nearest_entity_km ?? null,
    osmAttributed: props.osm_attributed ?? false,

    trend: null,
  };
}

/**
 * Fetch classified events.
 * Returns `{ hotspots, runId }`, or null when the backend is unreachable
 * or has no completed run (the caller then falls back to demo data).
 */
export async function fetchHotspots(options = {}) {
  try {
    const geojson = await getJSON("/events", options);
    const features = geojson.features ?? [];
    if (features.length === 0) return null;
    return { hotspots: features.map(adaptFeature), runId: geojson.run_id ?? null };
  } catch (err) {
    if (err.name !== "AbortError") {
      console.warn("fetchHotspots failed, falling back to demo data:", err.message);
    }
    return null;
  }
}

/** Full detail for one event, including the evidence chains. */
export async function fetchEventDetail(eventId) {
  try {
    const d = await getJSON(`/events/${encodeURIComponent(eventId)}`);
    return {
      id: d.event_id,
      name: d.name ?? d.event_id,
      region: null,
      lat: d.location?.latitude ?? null,
      lng: d.location?.longitude ?? null,

      classification: d.classification?.classification ?? "Uncertain",
      baseClassification: d.classification?.base_classification ?? null,
      confidence:
        d.classification?.confidence != null
          ? Math.round(d.classification.confidence * 100)
          : null,
      evidence: d.classification?.evidence ?? [],

      behaviorType: d.behavior?.behavior_type ?? null,
      behaviorStatus: d.behavior?.behavior_status ?? "Normal",
      anomalyScore: d.behavior?.anomaly_score ?? null,
      anomalyMethod: d.behavior?.anomaly_method ?? null,
      anomalyEvidence: d.behavior?.evidence ?? [],

      priorityScore: d.priority?.score ?? null,
      riskLevel: d.priority?.risk_level ?? null,
      priorityComponents: d.priority?.components ?? null,
      population: d.priority?.population_nearby ?? null,

      firstDetected: d.temporal?.first_detected ?? null,
      lastDetected: d.temporal?.last_detected ?? null,
      activeDays: d.temporal?.active_days ?? null,
      durationDays: d.temporal?.duration_days ?? null,
      detectionCount: d.temporal?.detection_count ?? null,
      persistence: d.temporal?.persistence_pct ?? null,

      meanFrp: d.thermal?.mean_frp ?? null,
      maxFrp: d.thermal?.max_frp ?? null,
      frpCv: d.thermal?.frp_cv ?? null,
      brightness: d.thermal?.max_brightness ?? null,

      diameterKm: d.spatial?.spatial_diameter_km ?? null,
      driftKm: d.spatial?.centroid_drift_km ?? null,
      spreadRate: d.spatial?.spread_rate_km_per_day ?? null,
      burstNeighbors: d.spatial?.burst_neighbor_count ?? null,

      nearestEntityLabel: d.industrial_context?.nearest_entity_label ?? null,
      nearestEntityKm: d.industrial_context?.nearest_entity_km ?? null,
      osmAttributed: d.industrial_context?.osm_attributed ?? false,
      nearestOsm: d.industrial_context?.nearest_osm ?? {},
    };
  } catch (err) {
    console.warn("fetchEventDetail failed:", err.message);
    return null;
  }
}

export async function fetchDashboardSummary() {
  try {
    return await getJSON("/dashboard/summary");
  } catch (err) {
    console.warn("fetchDashboardSummary failed:", err.message);
    return null;
  }
}

export async function checkBackendHealth() {
  try {
    return await getJSON("/health");
  } catch {
    return null;
  }
}

/** India bounding box; the backend caps the window at MAX_ANALYSIS_DAYS. */
export const INDIA_BBOX = [68.0, 6.0, 97.5, 37.5];

export async function startAnalysis({ bbox = INDIA_BBOX, days = 30 } = {}) {
  const end = new Date();
  const start = new Date();
  start.setDate(start.getDate() - days);

  const response = await fetch(`${V1}/analysis/run`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      bbox,
      start_date: start.toISOString().slice(0, 10),
      end_date: end.toISOString().slice(0, 10),
    }),
  });

  const body = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(body.detail || `Analysis request failed (${response.status})`);
  }
  return body;
}

export async function fetchRunStatus(runId) {
  return getJSON(`/analysis/runs/${encodeURIComponent(runId)}`);
}
