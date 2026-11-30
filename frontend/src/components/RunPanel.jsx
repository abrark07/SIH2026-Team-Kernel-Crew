import { useState } from "react";

import { REGIONS } from "../api/hotspots";

/**
 * Analysis controls.
 *
 * The source toggle matters more than it looks: the bundled VIIRS extract
 * lets the whole system be demonstrated with no API key and no network,
 * and reproduces the exact dataset the classifier was validated against.
 */
export default function RunPanel({ open, onClose, onRun, running, health, sampleCoverage }) {
  const sampleReady = sampleCoverage?.available;
  const liveReady = health?.firms_key_configured;

  const [source, setSource] = useState(sampleReady ? "sample" : "firms");
  const [regionId, setRegionId] = useState("india");
  // Default to the second half of the bundled month so the first half
  // serves as history: site-relative deviation and growth trend need a
  // baseline period before the analysis window.
  const defaultStart = (() => {
    if (!sampleCoverage?.start_date) return "2024-01-15";
    const from = new Date(sampleCoverage.start_date);
    from.setDate(from.getDate() + 14);
    return from.toISOString().slice(0, 10);
  })();

  const [startDate, setStartDate] = useState(defaultStart);
  const [endDate, setEndDate] = useState(sampleCoverage?.end_date ?? "2024-01-31");

  if (!open) return null;

  const region = REGIONS.find((r) => r.id === regionId) ?? REGIONS[0];
  const blocked = source === "sample" ? !sampleReady : !liveReady;

  function submit(event) {
    event.preventDefault();
    onRun({ bbox: region.bbox, startDate, endDate, source });
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-start justify-center bg-charcoal/40 pt-20 px-4"
      onClick={onClose}
    >
      <form
        onClick={(e) => e.stopPropagation()}
        onSubmit={submit}
        className="w-full max-w-lg bg-ivory border border-charcoal/20 rounded-lg shadow-xl p-6"
      >
        <div className="flex justify-between items-start mb-4">
          <div>
            <h2 className="font-serif text-xl text-teal font-bold">Run analysis</h2>
            <p className="text-xs text-gray-500 mt-0.5">
              Fetch thermal detections, classify, score and dispatch alerts.
            </p>
          </div>
          <button type="button" onClick={onClose}
                  className="text-charcoal/40 hover:text-charcoal text-xl leading-none">
            &times;
          </button>
        </div>

        <fieldset className="mb-4">
          <legend className="text-[11px] uppercase tracking-wide text-gray-500 mb-2">
            Data source
          </legend>
          <div className="space-y-2">
            <label className={`flex gap-3 items-start p-3 rounded border cursor-pointer transition-colors ${
              source === "sample" ? "border-teal bg-teal/5" : "border-charcoal/15"
            } ${!sampleReady ? "opacity-50" : ""}`}>
              <input type="radio" name="source" value="sample" checked={source === "sample"}
                     disabled={!sampleReady} onChange={() => setSource("sample")}
                     className="accent-teal mt-0.5" />
              <span>
                <span className="text-sm text-charcoal font-medium">Bundled dataset</span>
                <span className="block text-[11px] text-gray-500 leading-snug mt-0.5">
                  {sampleReady
                    ? `${sampleCoverage.detections.toLocaleString()} real NASA FIRMS VIIRS detections, ${sampleCoverage.start_date} to ${sampleCoverage.end_date}. No API key or network needed; reproduces the validated results exactly.`
                    : "Not available on this server."}
                </span>
              </span>
            </label>

            <label className={`flex gap-3 items-start p-3 rounded border cursor-pointer transition-colors ${
              source === "firms" ? "border-teal bg-teal/5" : "border-charcoal/15"
            } ${!liveReady ? "opacity-50" : ""}`}>
              <input type="radio" name="source" value="firms" checked={source === "firms"}
                     disabled={!liveReady} onChange={() => setSource("firms")}
                     className="accent-teal mt-0.5" />
              <span>
                <span className="text-sm text-charcoal font-medium">Live NASA FIRMS</span>
                <span className="block text-[11px] text-gray-500 leading-snug mt-0.5">
                  {liveReady
                    ? "Queries the FIRMS API for the selected window."
                    : "Requires FIRMS_MAP_KEY in backend/.env."}
                </span>
              </span>
            </label>
          </div>
        </fieldset>

        <div className="mb-4">
          <label className="block text-[11px] uppercase tracking-wide text-gray-500 mb-1.5">
            Region
          </label>
          <select value={regionId} onChange={(e) => setRegionId(e.target.value)}
                  className="w-full border border-charcoal/20 rounded px-3 py-2 text-sm bg-white">
            {REGIONS.map((r) => (
              <option key={r.id} value={r.id}>{r.label}</option>
            ))}
          </select>
          <p className="text-[10px] text-gray-400 mt-1 font-mono">
            bbox [{region.bbox.join(", ")}]
          </p>
        </div>

        <div className="grid grid-cols-2 gap-3 mb-5">
          <div>
            <label className="block text-[11px] uppercase tracking-wide text-gray-500 mb-1.5">
              From
            </label>
            <input type="date" value={startDate} onChange={(e) => setStartDate(e.target.value)}
                   className="w-full border border-charcoal/20 rounded px-3 py-2 text-sm bg-white" />
          </div>
          <div>
            <label className="block text-[11px] uppercase tracking-wide text-gray-500 mb-1.5">
              To
            </label>
            <input type="date" value={endDate} onChange={(e) => setEndDate(e.target.value)}
                   className="w-full border border-charcoal/20 rounded px-3 py-2 text-sm bg-white" />
          </div>
        </div>

        <div className="flex items-center justify-between gap-3">
          <p className="text-[10px] text-gray-400 leading-snug">
            Classification, anomaly scoring, exposure and alert dispatch all run
            on completion. Detections before the start date become the site
            baseline.
          </p>
          <button type="submit" disabled={running || blocked}
                  className="shrink-0 bg-teal text-ivory px-5 py-2 rounded text-sm font-medium
                             hover:bg-teal/90 disabled:opacity-40 disabled:cursor-not-allowed">
            {running ? "Running…" : "Run analysis"}
          </button>
        </div>
      </form>
    </div>
  );
}
