import { Link } from "react-router-dom";

import { behaviorStyleOf } from "../data/behaviorStyle";
import { classStyleOf } from "../data/classificationStyle";
import { count, num, percent, DASH } from "../data/format";

/**
 * Ranked watchlist beside the map.
 *
 * Every value is rendered through the null-safe formatters: live events
 * legitimately carry nulls (population has no data source yet), and the
 * previous unguarded `population.toLocaleString()` white-screened the
 * dashboard the moment real data arrived.
 */
// A watchlist is a shortlist. Rendering thousands of rows is both slow
// and useless -- an officer works down from the top.
const MAX_ROWS = 50;

export default function PriorityWatchlist({ hotspots, selectedId, onSelectHotspot }) {
  const sorted = [...hotspots].sort(
    (a, b) => (b.priorityScore ?? 0) - (a.priorityScore ?? 0)
  );
  const ranked = sorted.slice(0, MAX_ROWS);

  if (sorted.length === 0) {
    return (
      <div className="w-full h-full bg-ivory border-l border-charcoal/20 p-6">
        <h2 className="font-serif text-lg text-teal font-bold">Priority Watchlist</h2>
        <p className="text-xs text-gray-500 mt-2">
          No thermal events to rank yet. Run an analysis to populate this list.
        </p>
      </div>
    );
  }

  return (
    <div className="w-full h-full bg-ivory border-l border-charcoal/20 p-4 overflow-y-auto">
      <h2 className="font-serif text-lg text-teal font-bold">Priority Watchlist</h2>
      <p className="text-xs text-gray-500 mb-3">
        Ranked by classification, persistence, thermal intensity, exposure and
        behavioural deviation
        {sorted.length > MAX_ROWS && (
          <span className="block mt-0.5 text-gray-400">
            Top {MAX_ROWS} of {sorted.length.toLocaleString()} events &middot; full set in
            Priority rankings
          </span>
        )}
      </p>

      {ranked.map((h, i) => {
        const cls = classStyleOf(h.classification);
        const behavior = behaviorStyleOf(h.behaviorStatus);
        const isSelected = selectedId === h.id;

        return (
          <div
            key={h.id}
            onClick={() => onSelectHotspot(h.id)}
            className={`py-3 border-b border-charcoal/10 cursor-pointer hover:bg-gold/5 transition-colors ${
              isSelected ? "bg-gold/20 border-l-4 border-gold pl-2" : ""
            }`}
          >
            <div className="flex justify-between items-start gap-2">
              <span className="font-serif font-bold text-gold text-sm">
                {String(i + 1).padStart(2, "0")}
              </span>
              <div className="flex gap-1 flex-wrap justify-end">
                <span
                  className="text-[10px] text-white px-1.5 py-0.5 rounded"
                  style={{ background: cls.color }}
                  title={cls.description}
                >
                  {cls.label}
                </span>
                <span
                  className="text-[10px] text-white px-1.5 py-0.5 rounded"
                  style={{ background: behavior.color }}
                  title={behavior.description}
                >
                  {behavior.label}
                </span>
                {h.isIncident && (
                  <span
                    className="text-[10px] text-white px-1.5 py-0.5 rounded bg-red-700"
                    title="Short, thermally extreme event at a mapped facility"
                  >
                    Incident
                  </span>
                )}
              </div>
            </div>

            <div className="font-serif text-sm text-charcoal mt-1 leading-snug">
              {h.name}
            </div>

            <div className="text-xs text-gray-500 mt-0.5">
              Priority {num(h.priorityScore, { digits: 1 })}
              {" · "}
              {h.confidence != null ? `${h.confidence}% confidence` : "confidence n/a"}
              {h.anomalyScore != null && ` · deviation ${Math.round(h.anomalyScore)}`}
            </div>

            <div className="text-[11px] text-gray-400 mt-0.5">
              {h.activeDays != null
                ? `${count(h.activeDays)} active nights`
                : "activity n/a"}
              {h.persistence != null && ` · ${percent(h.persistence)} persistent`}
              {h.population != null
                ? ` · ${count(h.population)} people nearby`
                : ""}
            </div>

            {h.evidence?.[0] && (
              <div className="text-[11px] text-gray-500 italic mt-1 leading-snug">
                {h.evidence[0]}
              </div>
            )}

            <div className="flex items-center gap-2 mt-1.5">
              <div className="flex-1 bg-gray-200 h-1 rounded">
                <div
                  className="bg-gold h-1 rounded"
                  style={{ width: `${Math.min((h.priorityScore ?? 0) * 10, 100)}%` }}
                />
              </div>
              <Link
                to={`/facility/${encodeURIComponent(h.id)}`}
                onClick={(e) => e.stopPropagation()}
                className="text-[11px] text-gold underline shrink-0"
              >
                Detail
              </Link>
            </div>
          </div>
        );
      })}

      <p className="text-[10px] text-gray-400 mt-4 leading-relaxed">
        {DASH} indicates a value with no data source yet rather than a zero.
      </p>
    </div>
  );
}
