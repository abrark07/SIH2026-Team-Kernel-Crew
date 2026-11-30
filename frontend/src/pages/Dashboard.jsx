import { useState } from "react";
import { Link } from "react-router-dom";

import PriorityWatchlist from "../components/PriorityWatchlist";
import RunPanel from "../components/RunPanel";
import ThermalMap from "../components/ThermalMap";
import { behaviouralReportUrl } from "../api/hotspots";
import { useGeoSentinel } from "../hooks/useGeoSentinel";

function StatusBanner({ isDemo, analysis, summary, onRun }) {
  if (analysis.running) {
    return (
      <div className="px-6 py-2 bg-teal/10 border-b border-teal/20 text-xs text-teal flex items-center gap-2">
        <span className="w-1.5 h-1.5 rounded-full bg-teal animate-pulse" />
        <span>
          {analysis.message || "Analysis running…"}
          {analysis.detectionCount != null &&
            ` (${analysis.detectionCount.toLocaleString()} detections fetched)`}
        </span>
      </div>
    );
  }

  if (analysis.error) {
    return (
      <div className="px-6 py-2 bg-red-50 border-b border-red-200 text-xs text-red-700 flex items-center justify-between gap-4">
        <span>Analysis failed: {analysis.error}</span>
        <button onClick={onRun} className="underline shrink-0">Retry</button>
      </div>
    );
  }

  if (isDemo) {
    return (
      <div className="px-6 py-2 bg-gold/10 border-b border-gold/30 text-xs text-charcoal flex items-center justify-between gap-4">
        <span>
          <span className="font-semibold">Demonstration data.</span> No completed analysis
          run is available from the backend — these events are illustrative, not
          satellite observations.
        </span>
        <button
          onClick={onRun}
          className="shrink-0 bg-teal text-ivory px-3 py-1 rounded text-xs hover:bg-teal/90"
        >
          Run analysis
        </button>
      </div>
    );
  }

  return (
    <div className="px-6 py-2 bg-teal/5 border-b border-teal/10 text-xs text-charcoal/70 flex items-center justify-between gap-4">
      <span>
        Live results
        {summary?.latest_run_id && ` from ${summary.latest_run_id}`}
        {summary?.total_detections != null &&
          ` · ${summary.total_detections.toLocaleString()} FIRMS detections clustered into ${summary.total_events} events`}
      </span>
      <button onClick={onRun} className="text-teal underline shrink-0">
        Re-run analysis
      </button>
    </div>
  );
}

export default function Dashboard() {
  const {
    hotspots, summary, isDemo, loading, analysis, health, sampleCoverage, runAnalysis,
  } = useGeoSentinel();
  const [selectedId, setSelectedId] = useState(null);
  const [panelOpen, setPanelOpen] = useState(false);

  function handleRun(options) {
    setPanelOpen(false);
    runAnalysis(options);
  }

  if (loading) {
    return (
      <div className="h-screen w-screen flex items-center justify-center bg-ivory">
        <div className="flex flex-col items-center gap-3">
          <h1 className="font-serif text-4xl text-teal font-extrabold tracking-tight animate-pulse">
            GeoSentinel
          </h1>
          <p className="text-xs text-charcoal/50 tracking-widest uppercase">
            Scanning thermal signatures across India
          </p>
          <div className="flex gap-1.5 mt-2">
            {[0, 150, 300].map((delay) => (
              <span
                key={delay}
                className="w-1.5 h-1.5 rounded-full bg-gold animate-bounce"
                style={{ animationDelay: `${delay}ms` }}
              />
            ))}
          </div>
        </div>
      </div>
    );
  }

  const industrial = hotspots.filter((h) => h.classification === "Industrial").length;
  const abnormal = hotspots.filter((h) => h.behaviorStatus === "Abnormal").length;

  return (
    <div className="h-screen w-screen flex flex-col bg-ivory overflow-hidden">
      <header className="flex justify-between items-center px-6 py-4 border-b border-charcoal/10 flex-shrink-0">
        <div>
          <h1 className="font-serif text-3xl text-teal font-extrabold tracking-tight">
            GeoSentinel
          </h1>
          <p className="text-xs text-gray-500">
            Industrial Thermal Intelligence &middot; SIH 2026 &middot; PS 26162
          </p>
        </div>
        <div className="flex items-center gap-4">
          <Link to="/list" className="text-xs text-gold underline font-sans">
            Priority rankings
          </Link>
          <Link to="/alerts" className="text-xs text-gold underline font-sans">
            Alerts
          </Link>
          <button
            onClick={() => setPanelOpen(true)}
            className="text-xs bg-teal text-ivory px-3 py-1.5 rounded hover:bg-teal/90"
          >
            Run analysis
          </button>
          {!isDemo && (
            <a
              href={behaviouralReportUrl({ runId: summary?.latest_run_id })}
              className="text-xs text-gold underline font-sans"
              title="Download a filing-quality PDF with the full evidence chain"
            >
              Behavioural report (PDF)
            </a>
          )}
          <span className="text-xs text-charcoal font-mono">
            {hotspots.length} events &middot; {industrial} industrial &middot; {abnormal} abnormal
          </span>
        </div>
      </header>

      <StatusBanner
        isDemo={isDemo}
        analysis={analysis}
        summary={summary}
        onRun={() => setPanelOpen(true)}
      />

      <RunPanel
        open={panelOpen}
        onClose={() => setPanelOpen(false)}
        onRun={handleRun}
        running={analysis.running}
        health={health}
        sampleCoverage={sampleCoverage}
      />

      <div className="flex flex-1 min-h-0">
        <div className="w-[68%] h-full">
          <ThermalMap
            hotspots={hotspots}
            selectedId={selectedId}
            onSelectHotspot={setSelectedId}
          />
        </div>
        <div className="w-[32%] h-full">
          <PriorityWatchlist
            hotspots={hotspots}
            selectedId={selectedId}
            onSelectHotspot={setSelectedId}
          />
        </div>
      </div>
    </div>
  );
}
