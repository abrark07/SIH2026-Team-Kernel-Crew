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
    subtype: props.subtype ?? null,
    subtypeConfidence:
      props.subtype_confidence != null
        ? Math.round(props.subtype_confidence * 100)
        : null,
    subtypeEvidence: props.subtype_evidence ?? [],
    isIncident: props.is_industrial_incident ?? false,
    isSubpixelFlare: props.is_subpixel_flare ?? false,
    thermalContrast: props.thermal_contrast_k ?? null,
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
    deviationBasis: props.deviation_basis ?? null,
    siteDeviation: props.site_deviation ?? null,
    growthTrend: props.growth_trend ?? null,
    growthTrendPct: props.growth_trend_pct ?? null,
    persistence30d: props.persistence_30d ?? null,

    priorityScore: props.priority_score ?? null,
    riskLevel: props.risk_level ?? null,
    population: props.population_nearby ?? null,
    populationBand: props.population_band ?? null,
    exposureRadiusKm: props.exposure_radius_km ?? null,
    landCover: props.land_cover ?? null,
    registrationStatus: props.osm_attributed ? "Mapped facility" : "Unmapped",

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
      subtype: d.classification?.subtype ?? null,
      subtypeConfidence:
        d.classification?.subtype_confidence != null
          ? Math.round(d.classification.subtype_confidence * 100)
          : null,
      subtypeEvidence: d.classification?.subtype_evidence ?? [],
      isIncident: d.classification?.is_industrial_incident ?? false,
      isSubpixelFlare: d.classification?.is_subpixel_flare ?? false,
      thermalContrast: d.classification?.thermal_contrast_k ?? null,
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
      deviationBasis: d.behavior?.deviation_basis ?? null,
      siteDeviation: d.behavior?.site_deviation ?? null,
      growthTrend: d.behavior?.growth_trend ?? null,
      growthTrendPct: d.behavior?.growth_trend_pct ?? null,
      persistence30d: d.behavior?.persistence_30d ?? null,
      baselineMedianFrp: d.behavior?.baseline_median_frp ?? null,
      baselineActiveNights: d.behavior?.baseline_active_nights ?? null,

      priorityScore: d.priority?.score ?? null,
      riskLevel: d.priority?.risk_level ?? null,
      priorityComponents: d.priority?.components ?? null,
      population: d.priority?.population_nearby ?? null,
      populationBand: d.priority?.population_band ?? null,
      exposureRadiusKm: d.priority?.exposure_radius_km ?? null,
      priorityBasis: d.priority?.basis ?? null,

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
      nightly: d.thermal?.nightly ?? [],

      diameterKm: d.spatial?.spatial_diameter_km ?? null,
      driftKm: d.spatial?.centroid_drift_km ?? null,
      spreadRate: d.spatial?.spread_rate_km_per_day ?? null,
      burstNeighbors: d.spatial?.burst_neighbor_count ?? null,

      nearestEntityLabel: d.industrial_context?.nearest_entity_label ?? null,
      nearestEntityKm: d.industrial_context?.nearest_entity_km ?? null,
      osmAttributed: d.industrial_context?.osm_attributed ?? false,
      registrationStatus: d.industrial_context?.osm_attributed
        ? "Mapped facility"
        : "Unmapped",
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

/** Named regions so a demo does not require typing coordinates. */
export const REGIONS = [
  { id: "india", label: "All India", bbox: INDIA_BBOX },
  { id: "gujarat", label: "Gujarat industrial belt", bbox: [68.0, 20.0, 74.5, 24.8] },
  { id: "odisha", label: "Odisha / Jharkhand steel corridor", bbox: [83.0, 19.0, 88.0, 24.0] },
  { id: "punjab", label: "Punjab / Haryana (stubble belt)", bbox: [73.8, 28.0, 78.0, 32.6] },
  { id: "south", label: "Andhra / Telangana coast", bbox: [77.0, 12.5, 85.0, 19.5] },
];

export async function fetchSampleCoverage() {
  try {
    return await getJSON("/analysis/sample-coverage");
  } catch {
    return { available: false };
  }
}

export async function startAnalysis({
  bbox = INDIA_BBOX, startDate, endDate, days = 30, source = "sample",
} = {}) {
  let start = startDate;
  let end = endDate;
  if (!start || !end) {
    const to = new Date();
    const from = new Date();
    from.setDate(from.getDate() - days);
    start = from.toISOString().slice(0, 10);
    end = to.toISOString().slice(0, 10);
  }

  const response = await fetch(`${V1}/analysis/run`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ bbox, start_date: start, end_date: end, source }),
  });

  const body = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(body.detail || `Analysis request failed (${response.status})`);
  }
  return body;
}

export async function fetchHealth() {
  try {
    return await getJSON("/health");
  } catch {
    return null;
  }
}

export async function fetchSubscriptions() {
  try {
    return await getJSON("/alerts/subscriptions");
  } catch {
    return [];
  }
}

export async function createSubscription(payload) {
  const response = await fetch(`${V1}/alerts/subscriptions`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(body.detail || "Could not create subscription");
  return body;
}

export async function fetchRunStatus(runId) {
  return getJSON(`/analysis/runs/${encodeURIComponent(runId)}`);
}


/** Download the behavioural report PDF for a run. */
export function behaviouralReportUrl({ runId, minPriority } = {}) {
  const params = new URLSearchParams();
  if (runId) params.set("run_id", runId);
  if (minPriority != null) params.set("min_priority", String(minPriority));
  const query = params.toString();
  return `${V1}/reports/behavioural${query ? `?${query}` : ""}`;
}

export async function fetchAlertDeliveries(limit = 50) {
  try {
    return await getJSON(`/alerts/deliveries?limit=${limit}`);
  } catch (err) {
    console.warn("fetchAlertDeliveries failed:", err.message);
    return [];
  }
}

export async function evaluateAlerts(runId) {
  const response = await fetch(`${V1}/alerts/evaluate/${encodeURIComponent(runId)}`, {
    method: "POST",
  });
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(body.detail || "Alert evaluation failed");
  return body;
}
