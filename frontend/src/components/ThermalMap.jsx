import { useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import Map, { Layer, Marker, Popup, Source } from "react-map-gl/maplibre";
import "maplibre-gl/dist/maplibre-gl.css";

import { behaviorStyleOf } from "../data/behaviorStyle";
import { CLASSIFICATIONS, classStyleOf } from "../data/classificationStyle";
import { coords, num, percent } from "../data/format";

const ICON_PATHS = {
  "Natural Fire":
    "M12 2c-1 3-3 4-3 7a3 3 0 0 0 6 0c0-1-.5-1.5-1-2 .8 2 0 3-1 3a1.5 1.5 0 0 1-1.5-1.5c0-1.5 1.5-2 1.5-4 0-1.5-1-2.5-1-2.5zM8 13a4 4 0 1 0 8 0c0-3-2-4-2-7 3 2 5 5 5 9a7 7 0 1 1-14 0c0-2 1-3.5 2-5 0 1.5 1 3 1 3z",
  "Industrial": "M2 21V10l5 3V10l5 3V10l5 3V7l5-3v17H2z",
  "Uncertain":
    "M12 2 1 21h22L12 2zm0 6 6.5 11h-13L12 8zm-.9 3v4h1.8v-4h-1.8zm0 5v1.8h1.8V16h-1.8z",
};

function MarkerIcon({ classification, size, color, ringColor, confidence }) {
  const badgeSize = size + 14;
  // Unknown confidence must not render as a nearly invisible marker.
  const opacity = confidence == null ? 0.85 : Math.max(0.4, confidence / 100);

  return (
    <div
      title={confidence == null ? "Confidence not available" : `${confidence}% confidence`}
      style={{
        width: badgeSize,
        height: badgeSize,
        borderRadius: "50%",
        background: `radial-gradient(circle at 35% 30%, ${color}, ${color}dd 55%, ${color}99 100%)`,
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        border: ringColor ? `3px solid ${ringColor}` : "2px solid rgba(255,255,255,0.9)",
        boxShadow: ringColor
          ? "0 4px 10px rgba(0,0,0,0.55), inset 0 1px 2px rgba(255,255,255,0.5)"
          : "0 3px 8px rgba(0,0,0,0.5), inset 0 1px 2px rgba(255,255,255,0.4)",
        cursor: "pointer",
        transition: "all 0.2s ease",
        position: "relative",
        opacity,
      }}
    >
      <div
        style={{
          position: "absolute", top: "12%", left: "22%", width: "35%", height: "25%",
          borderRadius: "50%", background: "rgba(255,255,255,0.55)",
          filter: "blur(1px)", pointerEvents: "none",
        }}
      />
      <svg
        width={size}
        height={size}
        viewBox="0 0 24 24"
        fill="white"
        style={{ filter: "drop-shadow(0 1px 1px rgba(0,0,0,0.4))" }}
      >
        <path d={ICON_PATHS[classification] ?? ICON_PATHS["Uncertain"]} />
      </svg>
    </div>
  );
}

function toGeoJSON(hotspots) {
  return {
    type: "FeatureCollection",
    features: hotspots
      .filter((h) => h.lat != null && h.lng != null)
      .map((h) => ({
        type: "Feature",
        properties: { weight: h.priorityScore ?? 1 },
        geometry: { type: "Point", coordinates: [h.lng, h.lat] },
      })),
  };
}

export default function ThermalMap({ hotspots, selectedId, onSelectHotspot }) {
  const mapRef = useRef(null);
  const mapTilerKey = import.meta.env.VITE_MAPTILER_KEY;

  const [activeFilters, setActiveFilters] = useState(
    Object.fromEntries(CLASSIFICATIONS.map((c) => [c, true]))
  );
  const [showHeatmap, setShowHeatmap] = useState(false);

  const visible = hotspots.filter(
    (h) => activeFilters[h.classification] !== false && h.lat != null && h.lng != null
  );
  const selected = visible.find((h) => h.id === selectedId);
  const heatmapData = useMemo(() => toGeoJSON(visible), [visible]);

  useEffect(() => {
    if (selected && mapRef.current) {
      mapRef.current.flyTo({
        center: [selected.lng, selected.lat],
        zoom: 9, pitch: 55, bearing: -10, duration: 1800,
      });
    }
  }, [selectedId]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!mapTilerKey) {
    return (
      <div className="w-full h-full flex items-center justify-center bg-charcoal/5 p-8">
        <div className="max-w-md text-center">
          <h3 className="font-serif text-xl text-teal font-bold">Basemap unavailable</h3>
          <p className="text-sm text-charcoal/70 mt-2">
            <code className="bg-charcoal/10 px-1 rounded">VITE_MAPTILER_KEY</code> is not
            set. Copy <code className="bg-charcoal/10 px-1 rounded">.env.example</code> to{" "}
            <code className="bg-charcoal/10 px-1 rounded">.env</code> and add a free
            MapTiler key, then restart the dev server.
          </p>
          <p className="text-xs text-charcoal/50 mt-3">
            {visible.length} thermal events are loaded and listed on the right.
          </p>
        </div>
      </div>
    );
  }

  return (
    <div style={{ position: "relative", width: "100%", height: "100%" }}>
      <Map
        ref={mapRef}
        initialViewState={{ longitude: 79, latitude: 22, zoom: 4.2, pitch: 40, bearing: -10 }}
        style={{ width: "100%", height: "100%", position: "absolute", inset: 0 }}
        mapStyle={`https://api.maptiler.com/maps/hybrid/style.json?key=${mapTilerKey}`}
        terrain={{ source: "terrain-dem", exaggeration: 1.5 }}
      >
        <Source
          id="terrain-dem"
          type="raster-dem"
          url={`https://api.maptiler.com/tiles/terrain-rgb-v2/tiles.json?key=${mapTilerKey}`}
          tileSize={256}
        />

        {showHeatmap && (
          <Source id="heatmap-source" type="geojson" data={heatmapData}>
            <Layer
              id="heatmap-layer"
              type="heatmap"
              paint={{
                "heatmap-weight": ["interpolate", ["linear"], ["get", "weight"], 0, 0.3, 10, 1.5],
                "heatmap-intensity": 2.2,
                "heatmap-radius": 60,
                "heatmap-opacity": 0.95,
                "heatmap-color": [
                  "interpolate", ["linear"], ["heatmap-density"],
                  0, "rgba(0,0,0,0)",
                  0.1, "#3D1F5C", 0.3, "#7A2F8F", 0.5, "#D9A521",
                  0.7, "#E8621F", 1, "#B31217",
                ],
              }}
            />
          </Source>
        )}

        {!showHeatmap &&
          visible.map((h) => {
            const cls = classStyleOf(h.classification);
            const isSelected = selectedId === h.id;
            return (
              <Marker
                key={h.id}
                longitude={h.lng}
                latitude={h.lat}
                onClick={(e) => {
                  e.originalEvent.stopPropagation();
                  onSelectHotspot(h.id);
                }}
              >
                <MarkerIcon
                  classification={h.classification}
                  size={isSelected ? 20 : 15}
                  color={cls.color}
                  ringColor={isSelected ? "#B8923A" : null}
                  confidence={h.confidence}
                />
              </Marker>
            );
          })}

        {selected && !showHeatmap && (
          <Popup
            longitude={selected.lng}
            latitude={selected.lat}
            onClose={() => onSelectHotspot(null)}
            closeOnClick={false}
            maxWidth="300px"
          >
            <div className="font-sans text-charcoal p-1">
              <div className="font-serif font-bold text-sm leading-snug">{selected.name}</div>
              <div className="text-[10px] text-gray-500 font-mono mt-0.5">
                {coords(selected.lat, selected.lng)}
              </div>

              <div className="flex gap-1 flex-wrap mt-1.5">
                <span
                  className="text-xs text-white px-2 py-0.5 rounded"
                  style={{ background: classStyleOf(selected.classification).color }}
                >
                  {classStyleOf(selected.classification).label}
                </span>
                <span
                  className="text-xs text-white px-2 py-0.5 rounded"
                  style={{ background: behaviorStyleOf(selected.behaviorStatus).color }}
                >
                  {behaviorStyleOf(selected.behaviorStatus).label}
                </span>
              </div>

              <div className="text-xs mt-2 text-gray-600">
                {selected.confidence != null ? `${selected.confidence}% confidence` : "confidence n/a"}
                {selected.brightness != null && ` · ${num(selected.brightness)}K`}
                {selected.maxFrp != null && ` · ${num(selected.maxFrp, { digits: 1 })} MW peak`}
                {selected.persistence != null && ` · ${percent(selected.persistence)} persistent`}
              </div>

              {selected.evidence?.length > 0 && (
                <ul className="text-[11px] mt-2 text-gray-600 border-t border-charcoal/10 pt-2 space-y-1">
                  {selected.evidence.slice(0, 3).map((line, i) => (
                    <li key={i} className="flex gap-1.5">
                      <span className="text-gold">&bull;</span>
                      <span>{line}</span>
                    </li>
                  ))}
                </ul>
              )}

              {selected.anomalyEvidence?.[0] && (
                <div className="text-[11px] mt-2 text-gray-600 border-t border-charcoal/10 pt-2">
                  <span className="font-semibold">Behaviour: </span>
                  {selected.anomalyEvidence[0]}
                </div>
              )}

              <div className="flex justify-between items-center mt-2">
                <span className="text-xs italic">
                  Priority {num(selected.priorityScore, { digits: 1 })}
                </span>
                <Link
                  to={`/facility/${encodeURIComponent(selected.id)}`}
                  className="text-xs text-gold underline"
                >
                  Full detail
                </Link>
              </div>
            </div>
          </Popup>
        )}
      </Map>

      <div className="absolute top-4 left-4 bg-ivory/95 border border-charcoal/20 rounded-lg px-4 py-3 shadow-md">
        <div className="text-xs font-serif font-bold text-charcoal mb-2">Classify &amp; Filter</div>
        {CLASSIFICATIONS.map((category) => (
          <label key={category} className="flex items-center gap-2 mb-1.5 cursor-pointer select-none">
            <input
              type="checkbox"
              checked={activeFilters[category] !== false}
              onChange={() =>
                setActiveFilters((prev) => ({ ...prev, [category]: !prev[category] }))
              }
              className="accent-teal w-3.5 h-3.5"
            />
            <span
              className="w-3 h-3 rounded-full"
              style={{ background: classStyleOf(category).color }}
            />
            <span className="text-xs text-charcoal">{classStyleOf(category).label}</span>
            <span className="text-xs text-gray-400 ml-auto">
              ({hotspots.filter((h) => h.classification === category).length})
            </span>
          </label>
        ))}
        <div className="border-t border-charcoal/10 mt-2 pt-2">
          <label className="flex items-center gap-2 cursor-pointer select-none">
            <input
              type="checkbox"
              checked={showHeatmap}
              onChange={() => setShowHeatmap((v) => !v)}
              className="accent-gold w-3.5 h-3.5"
            />
            <span className="text-xs text-charcoal">Show density heatmap</span>
          </label>
        </div>
      </div>

      <div className="absolute top-4 right-4 bg-ivory/95 border border-charcoal/20 rounded-lg px-4 py-3 shadow-md">
        <div className="text-[10px] font-semibold text-charcoal mb-1.5 uppercase tracking-wide">
          Source type
        </div>
        {CLASSIFICATIONS.map((category) => (
          <div key={category} className="flex items-center gap-2 mb-1.5">
            <MarkerIcon
              classification={category}
              size={10}
              color={classStyleOf(category).color}
              confidence={100}
            />
            <span className="text-xs text-charcoal">{classStyleOf(category).label}</span>
          </div>
        ))}
        <div className="border-t border-charcoal/10 pt-2 mt-1 text-[10px] text-gray-500">
          <div className="font-semibold mb-1 uppercase tracking-wide">Behaviour</div>
          {["Normal", "Elevated", "Abnormal"].map((status) => (
            <div key={status} className="flex items-center gap-1.5 mb-1">
              <span
                className="w-2.5 h-2.5 rounded-full"
                style={{ background: behaviorStyleOf(status).color }}
              />
              {status}
            </div>
          ))}
        </div>
      </div>

      <div className="absolute bottom-4 left-4 bg-ivory/95 border border-charcoal/20 rounded-lg px-4 py-2 shadow-md">
        <span className="text-xs font-serif font-bold text-charcoal">
          Showing {visible.length} of {hotspots.length}
          {" · "}
          {hotspots.filter((h) => h.classification === "Industrial").length} industrial
          {" · "}
          {hotspots.filter((h) => h.behaviorStatus === "Abnormal").length} abnormal
        </span>
      </div>
    </div>
  );
}
