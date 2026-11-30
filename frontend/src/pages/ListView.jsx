import { useMemo, useState } from "react";
import { Link } from "react-router-dom";

import { BEHAVIOR_STATUSES, behaviorStyleOf } from "../data/behaviorStyle";
import { CLASSIFICATIONS, classStyleOf } from "../data/classificationStyle";
import { count, num, percent } from "../data/format";
import { useGeoSentinel } from "../hooks/useGeoSentinel";

const ALL = "All";
const PAGE_SIZE = 100;

export default function ListView() {
  const { hotspots, isDemo, loading } = useGeoSentinel();
  const [classFilter, setClassFilter] = useState(ALL);
  const [behaviorFilter, setBehaviorFilter] = useState(ALL);
  const [shown, setShown] = useState(PAGE_SIZE);

  const ranked = useMemo(
    () =>
      hotspots
        .filter((h) => classFilter === ALL || h.classification === classFilter)
        .filter((h) => behaviorFilter === ALL || h.behaviorStatus === behaviorFilter)
        .sort((a, b) => (b.priorityScore ?? 0) - (a.priorityScore ?? 0)),
    [hotspots, classFilter, behaviorFilter]
  );
  const page = ranked.slice(0, shown);

  if (loading) {
    return (
      <div className="min-h-screen bg-ivory p-8">
        <p className="text-sm text-charcoal/50">Loading thermal events…</p>
      </div>
    );
  }

  const countBy = (predicate) => hotspots.filter(predicate).length;

  return (
    <div className="min-h-screen bg-ivory p-8">
      <div className="flex justify-between items-start mb-2">
        <div>
          <h1 className="font-serif text-3xl text-teal font-bold">Priority Rankings</h1>
          <p className="text-sm italic text-gray-500 mt-1">
            Segregated by source type, ranked by the composite priority score
          </p>
        </div>
        <div className="flex gap-4">
          <Link to="/" className="text-gold underline font-sans text-sm">Map</Link>
          <Link to="/alerts" className="text-gold underline font-sans text-sm">Alerts</Link>
        </div>
      </div>

      {isDemo && (
        <p className="inline-block text-xs bg-gold/15 border border-gold/30 text-charcoal rounded px-2 py-1 mb-3">
          Demonstration data &mdash; not satellite observations.
        </p>
      )}

      <p className="text-xs text-charcoal mb-6">
        {countBy((h) => h.classification === "Industrial")} industrial &middot;{" "}
        {countBy((h) => h.classification === "Natural Fire")} natural fires &middot;{" "}
        {countBy((h) => h.classification === "Uncertain")} uncertain &middot;{" "}
        <span className="font-semibold" style={{ color: behaviorStyleOf("Abnormal").color }}>
          {countBy((h) => h.behaviorStatus === "Abnormal")} flagged abnormal
        </span>
      </p>

      <div className="flex gap-8">
        <div className="w-44 flex-shrink-0 text-xs font-sans text-charcoal space-y-1.5">
          <div className="text-[11px] text-gray-400 uppercase tracking-wide">Source type</div>
          {[ALL, ...CLASSIFICATIONS].map((option) => (
            <div
              key={option}
              onClick={() => setClassFilter(option)}
              className={`cursor-pointer ${
                classFilter === option ? "text-gold underline" : "hover:text-gold"
              }`}
            >
              {option === ALL ? ALL : classStyleOf(option).label}
            </div>
          ))}

          <div className="border-t border-charcoal/10 pt-2 mt-2 text-[11px] text-gray-400 uppercase tracking-wide">
            Behaviour
          </div>
          {[ALL, ...BEHAVIOR_STATUSES].map((option) => (
            <div
              key={option}
              onClick={() => setBehaviorFilter(option)}
              className={`cursor-pointer ${
                behaviorFilter === option ? "text-gold underline" : "hover:text-gold"
              }`}
            >
              {option}
            </div>
          ))}
        </div>

        <div className="flex-1 overflow-x-auto">
          {ranked.length === 0 ? (
            <p className="text-sm text-gray-500 py-8">No events match these filters.</p>
          ) : (
            <table className="w-full border-collapse">
              <thead>
                <tr className="text-xs uppercase tracking-wider text-gray-500 border-b border-charcoal/20">
                  {["Rank", "Location", "Type", "Subtype", "Behaviour", "Priority",
                    "Population", "Active nights", "Trend", "Registration"].map((heading) => (
                    <th key={heading} className="text-left py-2 font-sans font-normal whitespace-nowrap">
                      {heading}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {page.map((h, i) => (
                  <tr
                    key={h.id}
                    className={`border-b border-charcoal/10 hover:bg-gold/5 ${
                      i === 0 ? "bg-gold/10" : ""
                    }`}
                  >
                    <td className="py-3 font-serif font-bold text-gold">
                      {String(i + 1).padStart(2, "0")}
                    </td>
                    <td className="py-3 pr-4">
                      <Link
                        to={`/facility/${encodeURIComponent(h.id)}`}
                        className="font-serif text-sm hover:underline"
                      >
                        {h.name}
                      </Link>
                      {h.region && <span className="text-xs text-gray-400">, {h.region}</span>}
                    </td>
                    <td className="py-3 whitespace-nowrap">
                      <span
                        className="inline-block w-2 h-2 rounded-full mr-2"
                        style={{ background: classStyleOf(h.classification).color }}
                      />
                      <span className="text-xs">{classStyleOf(h.classification).label}</span>
                    </td>
                    <td className="py-3 text-xs whitespace-nowrap">
                      {h.subtype && h.subtype !== "Unclassified" ? h.subtype : "—"}
                    </td>
                    <td className="py-3">
                      <span
                        className="text-[10px] text-white px-2 py-0.5 rounded whitespace-nowrap"
                        style={{ background: behaviorStyleOf(h.behaviorStatus).color }}
                      >
                        {h.behaviorStatus}
                        {h.anomalyScore != null && ` (${Math.round(h.anomalyScore)})`}
                      </span>
                    </td>
                    <td className="py-3">
                      <div className="flex items-center gap-2">
                        <span className="font-serif font-bold text-sm">
                          {num(h.priorityScore, { digits: 1 })}
                        </span>
                        <div className="w-16 bg-gray-200 h-1.5 rounded">
                          <div
                            className="bg-gold h-1.5 rounded"
                            style={{ width: `${Math.min((h.priorityScore ?? 0) * 10, 100)}%` }}
                          />
                        </div>
                      </div>
                    </td>
                    <td className="py-3 text-sm">
                      {h.confidence != null ? `${h.confidence}%` : "—"}
                    </td>
                    <td className="py-3 text-sm">
                      {count(h.activeDays)}
                      {h.persistence != null && (
                        <span className="text-xs text-gray-400"> ({percent(h.persistence)})</span>
                      )}
                    </td>
                    <td className="py-3 text-xs text-gray-500 whitespace-nowrap">
                      {num(h.maxFrp, { digits: 1, suffix: " MW" })}
                    </td>
                    <td className="py-3 text-xs text-gray-500 whitespace-nowrap">
                      {h.osmAttributed && h.nearestEntityLabel
                        ? `${h.nearestEntityLabel} (${num(h.nearestEntityKm, { digits: 2, suffix: " km" })})`
                        : "none within 10 km"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}

          {ranked.length > page.length && (
            <div className="mt-5 text-center">
              <button
                onClick={() => setShown((n) => n + PAGE_SIZE)}
                className="text-sm text-teal border border-teal/30 rounded px-4 py-2
                           hover:bg-teal/5"
              >
                Show more &mdash; {page.length.toLocaleString()} of{" "}
                {ranked.length.toLocaleString()}
              </button>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
