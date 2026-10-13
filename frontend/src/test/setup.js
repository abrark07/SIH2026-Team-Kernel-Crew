import "@testing-library/jest-dom/vitest";
import { forwardRef } from "react";
import { vi } from "vitest";

// jsdom has no WebGL, so the MapLibre components are stubbed. The map is
// not what these tests are checking -- the data rendering paths are.
// forwardRef keeps ThermalMap's mapRef from warning.
vi.mock("react-map-gl/maplibre", () => {
  const Stub = forwardRef(function MapStub({ children }) {
    return children ?? null;
  });
  Stub.displayName = "MapStub";
  return {
    default: Stub,
    Map: Stub,
    Marker: Stub,
    Popup: Stub,
    Source: Stub,
    Layer: () => null,
  };
});

vi.mock("maplibre-gl/dist/maplibre-gl.css", () => ({}));
