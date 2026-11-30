import {
  BarElement, CategoryScale, Chart as ChartJS, Legend,
  LinearScale, LineElement, PointElement, Tooltip,
} from "chart.js";
import { Bar, Line } from "react-chartjs-2";

ChartJS.register(
  CategoryScale, LinearScale, BarElement, LineElement,
  PointElement, Tooltip, Legend,
);

const COMPONENT_LABELS = {
  classification: "Source type",
  persistence: "Persistence",
  thermal: "Thermal intensity",
  anomaly: "Behavioural deviation",
  proximity: "Infrastructure proximity",
  population: "Population exposed",
};

const TEAL = "#0E4749";
const GOLD = "#B8923A";
const GRID = "rgba(42, 39, 36, 0.08)";

/**
 * Horizontal bar of the weighted components behind a priority score.
 * Chart.js per the project's declared frontend stack.
 */
export function PriorityComponentsChart({ components }) {
  if (!components || Object.keys(components).length === 0) return null;

  const entries = Object.entries(components);
  const data = {
    labels: entries.map(([key]) => COMPONENT_LABELS[key] ?? key),
    datasets: [
      {
        label: "Component value",
        data: entries.map(([, value]) => Number(value)),
        backgroundColor: entries.map(([key]) =>
          key === "population" ? GOLD : TEAL
        ),
        borderRadius: 3,
        barThickness: 14,
      },
    ],
  };

  const options = {
    indexAxis: "y",
    responsive: true,
    maintainAspectRatio: false,
    // Deterministic rendering: animated bars start at zero, which makes
    // the chart unreliable in screenshots and print, and adds nothing to
    // a static breakdown.
    animation: false,
    plugins: {
      legend: { display: false },
      tooltip: {
        callbacks: {
          label: (ctx) => `${(ctx.parsed.x * 100).toFixed(0)}% of this component`,
        },
      },
    },
    scales: {
      x: {
        min: 0, max: 1,
        grid: { color: GRID },
        ticks: { callback: (v) => `${v * 100}%`, font: { size: 9 } },
      },
      y: { grid: { display: false }, ticks: { font: { size: 10 } } },
    },
  };

  return (
    <div style={{ height: entries.length * 26 + 40 }}>
      <Bar data={data} options={options} />
    </div>
  );
}

/** Real per-night radiative power, optionally against the site baseline. */
export function ThermalHistoryChart({ series, baseline, label = "Peak FRP (MW)" }) {
  if (!series || series.length === 0) return null;

  const datasets = [
    {
      label,
      data: series.map((point) => point.value),
      borderColor: TEAL,
      backgroundColor: "rgba(14, 71, 73, 0.12)",
      fill: true,
      tension: 0.3,
      pointRadius: 2,
      borderWidth: 2,
    },
  ];

  if (baseline != null) {
    datasets.push({
      label: "Site baseline",
      data: series.map(() => baseline),
      borderColor: GOLD,
      borderDash: [5, 4],
      pointRadius: 0,
      borderWidth: 1.5,
      fill: false,
    });
  }

  return (
    <div style={{ height: 190 }}>
      <Line
        data={{ labels: series.map((p) => p.label), datasets }}
        options={{
          responsive: true,
          maintainAspectRatio: false,
          animation: false,
          plugins: { legend: { labels: { font: { size: 10 }, boxWidth: 12 } } },
          scales: {
            x: { grid: { display: false }, ticks: { font: { size: 9 }, maxRotation: 0 } },
            y: { grid: { color: GRID }, ticks: { font: { size: 9 } } },
          },
        }}
      />
    </div>
  );
}
