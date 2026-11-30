import { useEffect, useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import Map, { Marker } from "react-map-gl/maplibre";
import "maplibre-gl/dist/maplibre-gl.css";
import {
  PriorityComponentsChart, ThermalHistoryChart,
} from "../components/charts/PriorityChart";

import { behaviorStyleOf } from "../data/behaviorStyle";
import { classStyleOf } from "../data/classificationStyle";
import { demoHotspots } from "../data/demoHotspots";
import { count, coords, km, num, percent, DASH } from "../data/format";
import { fetchEventDetail } from "../api/hotspots";

const COMPONENT_LABELS = {
  classification: "Source type",
  persistence: "Persistence",
  thermal: "Thermal intensity",
  anomaly: "Behavioural deviation",
  proximity: "Infrastructure proximity",
};

function Stat({ label, value, hint }) {
  return (
    <div>
      <div className="font-serif text-2xl text-teal font-bold leading-none">{value}</div>
      <div className="text-[11px] text-gray-500 mt-1 uppercase tracking-wide">{label}</div>
      {hint && <div className="text-[10px] text-gray-400 mt-0.5">{hint}</div>}
    </div>
  );
}

function EvidenceList({ title, items, accent }) {
  if (!items || items.length === 0) return null;
  return (
    <div>
      <h3 className="font-serif text-sm font-bold text-charcoal mb-2">{title}</h3>
      <ul className="space-y-1.5">
        {items.map((line, i) => (
          <li key={i} className="flex gap-2 text-xs text-charcoal/80 leading-relaxed">
            <span style={{ color: accent }} className="shrink-0">&bull;</span>
            <span>{line}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

function PriorityBreakdown({ components, score, basis }) {
  if (!components) return null;
  return (
    <div>
      <h3 className="font-serif text-sm font-bold text-charcoal mb-2">
        Why it ranks {num(score, { digits: 1 })}
      </h3>
      <PriorityComponentsChart components={components} />
      <p className="text-[10px] text-gray-400 mt-2 leading-relaxed">
        Components are normalised 0&ndash;1 and weighted into the 0&ndash;10 score.
        {basis === "no_population" &&
          " Population exposure is unavailable, so the remaining weights were renormalised."}
      </p>
    </div>
  );
}

function Chip({ label, color, title }) {
  return (
    <span
      className="text-xs text-white px-2.5 py-1 rounded"
      style={{ background: color }}
      title={title}
    >
      {label}
    </span>
  );
}

export default function FacilityDetail() {
  const { id } = useParams();
  const [hotspot, setHotspot] = useState(null);
  const [isDemo, setIsDemo] = useState(false);
  const [loading, setLoading] = useState(true);
  const mapTilerKey = import.meta.env.VITE_MAPTILER_KEY;

  useEffect(() => {
    let cancelled = false;

    async function load() {
      const live = await fetchEventDetail(id);
      if (cancelled) return;

      if (live) {
        setHotspot(live);
        setIsDemo(false);
      } else {
        const demo = demoHotspots.find((h) => h.id === id) ?? null;
        setHotspot(demo);
        setIsDemo(Boolean(demo));
      }
      setLoading(false);
    }

    load();
    return () => { cancelled = true; };
  }, [id]);

  // Actual observations only. The API returns one entry per night the
  // source was seen; nothing here is interpolated or synthesised.
  const chartSeries = useMemo(() => {
    if (!hotspot?.nightly?.length) return null;
    return hotspot.nightly.map((night) => ({
      label: night.date?.slice(5) ?? "",     // MM-DD
      value: night.max_frp,
    }));
  }, [hotspot]);

  if (loading) {
    return (
      <div className="min-h-screen bg-ivory p-8">
        <p className="text-sm text-charcoal/50">Loading event&hellip;</p>
      </div>
    );
  }

  if (!hotspot) {
    return (
      <div className="min-h-screen bg-ivory p-8">
        <Link to="/" className="text-gold underline text-sm">&larr; Back to map</Link>
        <h1 className="font-serif text-2xl text-teal font-bold mt-4">Event not found</h1>
        <p className="text-sm text-charcoal/70 mt-2">
          No event with id <code className="bg-charcoal/10 px-1 rounded">{id}</code> exists
          in the current analysis run. It may belong to an earlier run.
        </p>
      </div>
    );
  }

  const cls = classStyleOf(hotspot.classification);
  const behavior = behaviorStyleOf(hotspot.behaviorStatus);

  return (
    <div className="min-h-screen bg-ivory p-8">
      <div className="flex justify-between items-start">
        <Link to="/" className="text-gold underline text-sm">&larr; Back to map</Link>
        <Link to="/list" className="text-gold underline text-sm">Priority rankings</Link>
      </div>

      {isDemo && (
        <p className="inline-block text-xs bg-gold/15 border border-gold/30 text-charcoal rounded px-2 py-1 mt-4">
          Demonstration data &mdash; not satellite observations.
        </p>
      )}

      <h1 className="font-serif text-4xl text-teal font-bold mt-2 leading-tight">
        {hotspot.name}
      </h1>
      <p className="text-xs text-charcoal/50 font-mono mt-1">
        {hotspot.id} &middot; {coords(hotspot.lat, hotspot.lng)}
        {hotspot.region && ` · ${hotspot.region}`}
      </p>

      <div className="flex gap-2 flex-wrap mt-3">
        <span
          className="text-xs text-white px-2.5 py-1 rounded"
          style={{ background: cls.color }}
          title={cls.description}
        >
          {cls.label}
        </span>
        <span
          className="text-xs text-white px-2.5 py-1 rounded"
          style={{ background: behavior.color }}
          title={behavior.description}
        >
          Behaviour: {behavior.label}
        </span>
        {hotspot.riskLevel && (
          <span className="text-xs border border-charcoal/30 text-charcoal px-2.5 py-1 rounded capitalize">
            {hotspot.riskLevel} risk
          </span>
        )}
        {hotspot.subtype && hotspot.subtype !== "Unclassified" && (
          <Chip
            label={hotspot.subtype}
            color="#2A2724"
            title={`Subtype confidence ${hotspot.subtypeConfidence ?? "n/a"}%`}
          />
        )}
        {hotspot.isIncident && (
          <Chip label="Industrial incident" color="#B31217"
                title="Short, thermally extreme event at a mapped facility" />
        )}
        {hotspot.behaviorType && (
          <span className="text-xs border border-charcoal/30 text-charcoal px-2.5 py-1 rounded">
            {hotspot.behaviorType} signature
          </span>
        )}
        {hotspot.registrationStatus && (
          <span className="text-xs border border-charcoal/30 text-charcoal px-2.5 py-1 rounded">
            {hotspot.registrationStatus}
          </span>
        )}
      </div>

      {hotspot.baseClassification &&
        hotspot.baseClassification !== hotspot.classification && (
          <p className="text-[11px] text-charcoal/60 mt-3 border-l-2 border-gold pl-3 py-1">
            The frozen V11 rule classified this as{" "}
            <span className="font-semibold">{hotspot.baseClassification}</span>; the
            three-class refinement reclassified it as{" "}
            <span className="font-semibold">{hotspot.classification}</span>.
          </p>
        )}

      <div className="grid grid-cols-2 md:grid-cols-4 lg:grid-cols-6 gap-6 mt-8 pb-8 border-b border-charcoal/10">
        <Stat label="Priority" value={num(hotspot.priorityScore, { digits: 1 })} hint="0–10" />
        <Stat
          label="Confidence"
          value={hotspot.confidence != null ? `${hotspot.confidence}%` : DASH}
        />
        <Stat
          label="Deviation"
          value={hotspot.anomalyScore != null ? Math.round(hotspot.anomalyScore) : DASH}
          hint={hotspot.anomalyMethod ?? undefined}
        />
        <Stat label="Active nights" value={count(hotspot.activeDays)} hint={
          hotspot.durationDays != null ? `of ${hotspot.durationDays} observed` : undefined
        } />
        <Stat label="Peak FRP" value={num(hotspot.maxFrp, { digits: 1 })} hint="MW" />
        <Stat label="Peak brightness" value={num(hotspot.brightness)} hint="Kelvin" />
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-8 mt-8">
        <div className="space-y-8">
          <EvidenceList
            title="Why it is classified this way"
            items={hotspot.evidence}
            accent={cls.color}
          />
          <EvidenceList
            title="Behavioural assessment"
            items={hotspot.anomalyEvidence}
            accent={behavior.color}
          />
        </div>

        <div className="space-y-8">
          <PriorityBreakdown
            components={hotspot.priorityComponents}
            score={hotspot.priorityScore}
            basis={hotspot.priorityBasis}
          />

          <div>
            <h3 className="font-serif text-sm font-bold text-charcoal mb-2">
              Observation record
            </h3>
            <dl className="text-xs space-y-1.5">
              {[
                ["First detected", hotspot.firstDetected ?? DASH],
                ["Last detected", hotspot.lastDetected ?? DASH],
                ["Detections", count(hotspot.detectionCount)],
                ["Persistence", percent(hotspot.persistence)],
                ["Mean FRP", num(hotspot.meanFrp, { digits: 1, suffix: " MW" })],
                ["FRP volatility (CV)", num(hotspot.frpCv, { digits: 2 })],
                ["Footprint", km(hotspot.diameterKm)],
                ["Centroid drift", km(hotspot.driftKm)],
                ["Spread rate", hotspot.spreadRate != null
                  ? `${hotspot.spreadRate.toFixed(2)} km/day` : DASH],
                ["Co-located events", count(hotspot.burstNeighbors)],
                ["Population nearby", hotspot.population != null
                  ? `${count(hotspot.population)} (${hotspot.populationBand ?? "n/a"})`
                  : `${DASH} (grid not installed)`],
                ["Exposure radius", hotspot.exposureRadiusKm != null
                  ? `${hotspot.exposureRadiusKm} km` : DASH],
                ["Registration status", hotspot.registrationStatus ?? DASH],
                ["Growth trend", hotspot.growthTrend
                  ? `${hotspot.growthTrend}${hotspot.growthTrendPct != null
                      ? ` (${hotspot.growthTrendPct > 0 ? "+" : ""}${hotspot.growthTrendPct}%)` : ""}`
                  : DASH],
                ["30-day persistence", hotspot.persistence30d != null
                  ? percent(hotspot.persistence30d * 100) : DASH],
                ["Deviation measured vs", hotspot.deviationBasis === "site"
                  ? `this site's own history (${hotspot.baselineActiveNights ?? "?"} nights)`
                  : "the analysed batch"],
                ["Thermal contrast (TI4-TI5)", hotspot.thermalContrast != null
                  ? `${hotspot.thermalContrast.toFixed(1)} K` : DASH],
              ].map(([label, value]) => (
                <div key={label} className="flex justify-between gap-4 border-b border-charcoal/5 pb-1">
                  <dt className="text-gray-500">{label}</dt>
                  <dd className="text-charcoal font-mono text-right">{value}</dd>
                </div>
              ))}
            </dl>
          </div>

          <div>
            <h3 className="font-serif text-sm font-bold text-charcoal mb-2">
              Industrial context
            </h3>
            {hotspot.osmAttributed ? (
              <p className="text-xs text-charcoal/80">
                Nearest mapped infrastructure:{" "}
                <span className="font-semibold">{hotspot.nearestEntityLabel}</span> at{" "}
                {km(hotspot.nearestEntityKm)}.
              </p>
            ) : (
              <p className="text-xs text-charcoal/80">
                No mapped industrial infrastructure within 10 km &mdash; a candidate{" "}
                <span className="font-semibold">unmapped</span> source. Absence from
                OpenStreetMap reflects map coverage, not registration status.
              </p>
            )}
          </div>
        </div>

        <div className="space-y-4">
          <h3 className="font-serif text-sm font-bold text-charcoal">Location</h3>
          {hotspot.lat != null ? (
            <div className="h-64 rounded overflow-hidden border border-charcoal/10">
              <Map
                initialViewState={{
                  longitude: hotspot.lng, latitude: hotspot.lat, zoom: 11, pitch: 45,
                }}
                style={{ width: "100%", height: "100%" }}
                mapStyle={
                  mapTilerKey
                    ? `https://api.maptiler.com/maps/hybrid/style.json?key=${mapTilerKey}`
                    : {
                        version: 8, sources: {},
                        layers: [{ id: "bg", type: "background",
                                   paint: { "background-color": "#101f21" } }],
                      }
                }
              >
                <Marker longitude={hotspot.lng} latitude={hotspot.lat}>
                  <div
                    style={{
                      width: 18, height: 18, borderRadius: "50%",
                      background: cls.color, border: "3px solid #B8923A",
                      boxShadow: "0 2px 6px rgba(0,0,0,0.5)",
                    }}
                  />
                </Marker>
              </Map>
            </div>
          ) : (
            <p className="text-xs text-charcoal/60">No location for this event.</p>
          )}

          <div>
            <h3 className="font-serif text-sm font-bold text-charcoal mb-1">
              Radiative power
            </h3>
            {chartSeries ? (
              <>
                <ThermalHistoryChart
                  series={chartSeries}
                  baseline={hotspot.baselineMedianFrp}
                />
                <p className="text-[10px] text-gray-400 mt-1 leading-relaxed">
                  {chartSeries.length} night{chartSeries.length === 1 ? "" : "s"} this
                  source was actually detected
                  {hotspot.baselineMedianFrp != null
                    ? ", against this site's own rolling baseline."
                    : ". No site baseline yet - a longer archive is needed."}
                </p>
              </>
            ) : (
              <p className="text-xs text-charcoal/60 leading-relaxed">
                No per-night observations available for this event.
              </p>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
