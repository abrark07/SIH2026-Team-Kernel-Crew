/**
 * Shared data layer for every view.
 *
 * Previously Dashboard fetched live data while ListView and
 * FacilityDetail imported the mock array directly, so the three views
 * could disagree about what was on screen. They all read from here now.
 */

import { useCallback, useEffect, useRef, useState } from "react";

import {
  fetchDashboardSummary,
  fetchHealth,
  fetchHotspots,
  fetchRunStatus,
  fetchSampleCoverage,
  startAnalysis,
} from "../api/hotspots";
import { demoHotspots } from "../data/demoHotspots";

const POLL_INTERVAL_MS = 2500;
const POLL_TIMEOUT_MS = 10 * 60 * 1000;
const TERMINAL = new Set(["completed", "failed"]);

export function useGeoSentinel() {
  const [hotspots, setHotspots] = useState([]);
  const [summary, setSummary] = useState(null);
  const [runId, setRunId] = useState(null);
  const [isDemo, setIsDemo] = useState(false);
  const [loading, setLoading] = useState(true);
  const [analysis, setAnalysis] = useState({ running: false, status: null, error: null });
  const [health, setHealth] = useState(null);
  const [sampleCoverage, setSampleCoverage] = useState(null);

  const pollTimer = useRef(null);

  const load = useCallback(async (signal) => {
    const [live, liveSummary, serverHealth, coverage] = await Promise.all([
      fetchHotspots({ signal }),
      fetchDashboardSummary(),
      fetchHealth(),
      fetchSampleCoverage(),
    ]);
    setHealth(serverHealth);
    setSampleCoverage(coverage);

    if (live && live.hotspots.length > 0) {
      setHotspots(live.hotspots);
      setRunId(live.runId);
      setIsDemo(false);
    } else {
      setHotspots(demoHotspots);
      setRunId(null);
      setIsDemo(true);
    }

    setSummary(liveSummary?.has_data ? liveSummary : null);
    setLoading(false);
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    load(controller.signal);
    return () => {
      controller.abort();
      if (pollTimer.current) clearTimeout(pollTimer.current);
    };
  }, [load]);

  /** Kick off an analysis and poll until it reaches a terminal state. */
  const runAnalysis = useCallback(
    async (options) => {
      setAnalysis({ running: true, status: "queued", error: null });

      let started;
      try {
        started = await startAnalysis(options);
      } catch (err) {
        setAnalysis({ running: false, status: "failed", error: err.message });
        return;
      }

      const deadline = Date.now() + POLL_TIMEOUT_MS;

      const poll = async () => {
        if (Date.now() > deadline) {
          setAnalysis({
            running: false,
            status: "failed",
            error: "Analysis timed out. Check the backend logs.",
          });
          return;
        }

        let run;
        try {
          run = await fetchRunStatus(started.run_id);
        } catch (err) {
          setAnalysis({ running: false, status: "failed", error: err.message });
          return;
        }

        setAnalysis({
          running: !TERMINAL.has(run.status),
          status: run.status,
          message: run.message,
          error: run.error ?? null,
          detectionCount: run.detection_count,
          eventCount: run.event_count,
          alertsSent: run.alerts_sent,
          source: run.source,
        });

        if (TERMINAL.has(run.status)) {
          if (run.status === "completed") await load();
          return;
        }
        pollTimer.current = setTimeout(poll, POLL_INTERVAL_MS);
      };

      poll();
    },
    [load]
  );

  return {
    hotspots,
    summary,
    runId,
    isDemo,
    loading,
    analysis,
    health,
    sampleCoverage,
    runAnalysis,
    refresh: load,
  };
}
