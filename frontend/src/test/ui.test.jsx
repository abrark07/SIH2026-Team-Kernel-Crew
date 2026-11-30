/**
 * UI regression tests.
 *
 * The bug class these exist to prevent: the dashboard used to call
 * `h.population.toLocaleString()` unguarded while the API adapter set
 * `population: null`, so the entire page white-screened the moment real
 * backend data arrived. Any view that cannot render a null-heavy live
 * response is a broken view.
 */

import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { adaptFeature } from "../api/hotspots";
import PriorityWatchlist from "../components/PriorityWatchlist";
import { demoHotspots } from "../data/demoHotspots";
import Dashboard from "../pages/Dashboard";
import FacilityDetail from "../pages/FacilityDetail";
import ListView from "../pages/ListView";
import {
  emptySummary,
  liveFeature,
  sparseFeature,
  stubFetch,
} from "./fixtures";

function renderAt(path, element, route = path) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path={route} element={element} />
      </Routes>
    </MemoryRouter>
  );
}

afterEach(() => vi.restoreAllMocks());

// --- adapter ----------------------------------------------------

describe("adaptFeature", () => {
  it("maps the backend contract onto the canonical UI shape", () => {
    const h = adaptFeature(liveFeature);
    expect(h.id).toBe("EVT-00007");
    expect(h.lat).toBe(21.19);
    expect(h.lng).toBe(72.8505);
    expect(h.classification).toBe("Industrial");
    expect(h.confidence).toBe(92);          // 0-1 -> percent
    expect(h.behaviorStatus).toBe("Abnormal");
    expect(h.priorityScore).toBe(8.1);
    expect(h.evidence).toHaveLength(2);
  });

  it("never invents a population figure", () => {
    expect(adaptFeature(liveFeature).population).toBeNull();
  });

  it("survives a feature where almost everything is null", () => {
    const h = adaptFeature(sparseFeature);
    expect(h.id).toBe("EVT-00042");
    expect(h.maxFrp).toBeNull();
    expect(h.activeDays).toBeNull();
  });

  it("produces the same keys as the demo dataset", () => {
    const live = Object.keys(adaptFeature(liveFeature));
    const demo = Object.keys(demoHotspots[0]);
    // Every key the live adapter emits must exist in demo data too, or a
    // view that works live will break on the demo fallback (and vice versa).
    expect(demo).toEqual(expect.arrayContaining(live));
  });
});

// --- the original crash -----------------------------------------

describe("PriorityWatchlist", () => {
  it("renders live data with null population without crashing", () => {
    const hotspots = [liveFeature, sparseFeature].map(adaptFeature);
    render(
      <MemoryRouter>
        <PriorityWatchlist hotspots={hotspots} selectedId={null} onSelectHotspot={() => {}} />
      </MemoryRouter>
    );
    expect(screen.getByText("Priority Watchlist")).toBeInTheDocument();
    expect(screen.getByText(/Power plant - 21.190/)).toBeInTheDocument();
    expect(screen.getByText(/Unmapped thermal source/)).toBeInTheDocument();
  });

  it("orders by priority score, highest first", () => {
    const hotspots = [sparseFeature, liveFeature].map(adaptFeature);
    render(
      <MemoryRouter>
        <PriorityWatchlist hotspots={hotspots} selectedId={null} onSelectHotspot={() => {}} />
      </MemoryRouter>
    );
    const names = screen.getAllByText(/21.190|25.400/).map((n) => n.textContent);
    expect(names[0]).toMatch(/21.190/);
  });

  it("handles an empty event set", () => {
    render(
      <MemoryRouter>
        <PriorityWatchlist hotspots={[]} selectedId={null} onSelectHotspot={() => {}} />
      </MemoryRouter>
    );
    expect(screen.getByText(/No thermal events to rank/)).toBeInTheDocument();
  });

  it("renders the demo dataset too", () => {
    render(
      <MemoryRouter>
        <PriorityWatchlist hotspots={demoHotspots} selectedId={null} onSelectHotspot={() => {}} />
      </MemoryRouter>
    );
    expect(screen.getByText("Kakinada Petrochemical Zone")).toBeInTheDocument();
  });
});

// --- dashboard --------------------------------------------------

describe("Dashboard", () => {
  beforeEach(() => { vi.stubGlobal("fetch", stubFetch()); });

  it("renders live backend events and labels them live", async () => {
    renderAt("/", <Dashboard />);
    await waitFor(() =>
      expect(screen.getByText(/Power plant - 21.190/)).toBeInTheDocument()
    );
    expect(screen.getByText(/Live results/)).toBeInTheDocument();
    expect(screen.queryByText(/Demonstration data/)).not.toBeInTheDocument();
  });

  it("falls back to demo data and says so when no run has completed", async () => {
    vi.stubGlobal(
      "fetch",
      stubFetch({
        events: { type: "FeatureCollection", features: [] },
        dashboard: emptySummary,
      })
    );
    renderAt("/", <Dashboard />);
    await waitFor(() =>
      expect(screen.getByText(/Demonstration data/)).toBeInTheDocument()
    );
    expect(screen.getByText("Kakinada Petrochemical Zone")).toBeInTheDocument();
  });

  it("falls back to demo data when the backend is unreachable", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => { throw new Error("ECONNREFUSED"); }));
    renderAt("/", <Dashboard />);
    await waitFor(() =>
      expect(screen.getByText(/Demonstration data/)).toBeInTheDocument()
    );
  });
});

// --- list view --------------------------------------------------

describe("ListView", () => {
  it("reads live data from the API, not the demo array", async () => {
    vi.stubGlobal("fetch", stubFetch());
    renderAt("/list", <ListView />);
    await waitFor(() =>
      expect(screen.getByText(/Power plant - 21.190/)).toBeInTheDocument()
    );
    // The old implementation imported the mock array unconditionally.
    expect(screen.queryByText("Kakinada Petrochemical Zone")).not.toBeInTheDocument();
  });

  it("renders a row whose every numeric field is null", async () => {
    vi.stubGlobal("fetch", stubFetch({
      events: { type: "FeatureCollection", run_id: "RUN-0001", features: [sparseFeature] },
    }));
    renderAt("/list", <ListView />);
    await waitFor(() =>
      expect(screen.getByText(/Unmapped thermal source/)).toBeInTheDocument()
    );
    expect(screen.getByText(/none within 10 km/)).toBeInTheDocument();
  });
});

// --- facility detail --------------------------------------------

describe("FacilityDetail", () => {
  it("shows the full evidence chain for a live event", async () => {
    vi.stubGlobal("fetch", vi.fn(async (url) => {
      if (String(url).includes("/events/EVT-00007")) {
        return {
          ok: true,
          status: 200,
          json: async () => ({
            event_id: "EVT-00007",
            name: "Power plant - 21.190, 72.850",
            location: { latitude: 21.19, longitude: 72.8505 },
            classification: {
              classification: "Industrial",
              base_classification: "Uncertain",
              confidence: 0.92,
              evidence: ["Power plant mapped 0.16 km away"],
              subtype: "Gas Flare", subtype_confidence: 0.8,
              subtype_evidence: ["Sub-pixel thermal contrast 48 K"],
              is_industrial_incident: true, is_subpixel_flare: true,
              thermal_contrast_k: 48.2,
            },
            behavior: {
              behavior_type: "Persistent",
              behavior_status: "Abnormal",
              anomaly_score: 100,
              anomaly_method: "isolation_forest",
              evidence: ["Peak radiative power is 16.4x the median"],
            },
            temporal: { active_days: 2, duration_days: 2, detection_count: 8, persistence_pct: 100 },
            thermal: { mean_frp: 380.2, max_frp: 441.3, frp_cv: 0.1, max_brightness: 371.2 },
            spatial: { spatial_diameter_km: 0.4, centroid_drift_km: 0.1, spread_rate_km_per_day: 0.0, burst_neighbor_count: 0 },
            industrial_context: {
              nearest_entity_label: "Power plant", nearest_entity_km: 0.16,
              osm_attributed: true, nearest_osm: {},
            },
            priority: {
              score: 8.1, risk_level: "high", basis: "full",
              components: {
                classification: 1, persistence: 0.07, thermal: 1,
                anomaly: 1, proximity: 0.97, population: 0.87,
              },
              population_nearby: 96014, population_band: "high",
              exposure_radius_km: 5.0,
            },
          }),
        };
      }
      return { ok: false, status: 404, json: async () => ({}) };
    }));

    renderAt("/facility/EVT-00007", <FacilityDetail />, "/facility/:id");

    await waitFor(() =>
      expect(screen.getByText("Power plant - 21.190, 72.850")).toBeInTheDocument()
    );
    expect(screen.getByText(/Power plant mapped 0.16 km away/)).toBeInTheDocument();
    expect(screen.getByText(/Peak radiative power is 16.4x the median/)).toBeInTheDocument();
    expect(screen.getByText(/Why it ranks 8.1/)).toBeInTheDocument();
    // V11 disagreement must be surfaced, not hidden.
    expect(screen.getByText(/frozen V11 rule classified this as/)).toBeInTheDocument();
    // Subtype and the incident flag must surface.
    expect(screen.getByText("Gas Flare")).toBeInTheDocument();
    expect(screen.getByText(/Industrial incident/)).toBeInTheDocument();
    // Population is now real, and labelled with its exposure band.
    expect(screen.getByText(/96,014/)).toBeInTheDocument();
    // Nothing synthesised: only observed nights are plotted.
    expect(screen.getByText(/Radiative power/)).toBeInTheDocument();
  });

  it("falls back to the demo record and labels it", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => ({ ok: false, status: 404, json: async () => ({}) })));
    renderAt("/facility/HS-4521", <FacilityDetail />, "/facility/:id");
    await waitFor(() =>
      expect(screen.getByText("Kakinada Petrochemical Zone")).toBeInTheDocument()
    );
    expect(screen.getByText(/Demonstration data/)).toBeInTheDocument();
  });

  it("shows a useful message for an unknown event id", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => ({ ok: false, status: 404, json: async () => ({}) })));
    renderAt("/facility/EVT-99999", <FacilityDetail />, "/facility/:id");
    await waitFor(() => expect(screen.getByText("Event not found")).toBeInTheDocument());
  });

  // An unmapped source is the project's headline finding, so the words used to
  // describe it matter.  Absence from OpenStreetMap is evidence about the map;
  // it is not evidence that a facility is unregistered or unlawful, and the UI
  // must never say otherwise.
  it("describes a source with no OSM match as unmapped, never unregistered", async () => {
    vi.stubGlobal("fetch", vi.fn(async (url) => {
      if (!String(url).includes("/events/EVT-00042")) {
        return { ok: false, status: 404, json: async () => ({}) };
      }
      return {
        ok: true,
        status: 200,
        json: async () => ({
          event_id: "EVT-00042",
          name: "Unmapped thermal source - 23.557, 87.240",
          location: { latitude: 23.557, longitude: 87.24 },
          classification: {
            classification: "Industrial", base_classification: "Industrial",
            confidence: 0.75,
            evidence: ["No OSM match - candidate unmapped industrial source"],
            subtype: "Industrial (Other)", subtype_confidence: 0.6,
            subtype_evidence: [], is_industrial_incident: false,
            is_subpixel_flare: false, thermal_contrast_k: 12.0,
          },
          behavior: {
            behavior_type: "Persistent", behavior_status: "Normal",
            anomaly_score: 40, anomaly_method: "isolation_forest", evidence: [],
          },
          temporal: { active_days: 10, duration_days: 13, detection_count: 24, persistence_pct: 77 },
          thermal: { mean_frp: 4.1, max_frp: 5.48, frp_cv: 0.3, max_brightness: 330.0 },
          spatial: { spatial_diameter_km: 1.888, centroid_drift_km: 0.2, spread_rate_km_per_day: 0.0, burst_neighbor_count: 0 },
          industrial_context: {
            nearest_entity_label: null, nearest_entity_km: null,
            osm_attributed: false, nearest_osm: {},
          },
          priority: {
            score: 7.5, risk_level: "high", basis: "full",
            components: { classification: 1, persistence: 0.77, thermal: 0.4, anomaly: 0.4, proximity: 0, population: 0.6 },
            population_nearby: 147769, population_band: "high", exposure_radius_km: 5.0,
          },
        }),
      };
    }));

    const { container } = renderAt("/facility/EVT-00042", <FacilityDetail />, "/facility/:id");
    await waitFor(() =>
      expect(screen.getByText(/Unmapped thermal source/)).toBeInTheDocument()
    );

    // The bounded claim is stated, with its reason.
    expect(screen.getByText(/No mapped industrial infrastructure within 10 km/))
      .toBeInTheDocument();
    expect(screen.getByText(/reflects map coverage, not registration status/))
      .toBeInTheDocument();

    // And the overclaim never appears in anything the user can read.
    expect(container.textContent).not.toMatch(/unregistered|illegal|unlicen[sc]ed/i);
  });
});
