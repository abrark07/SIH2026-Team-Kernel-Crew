import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";

import {
  REGIONS, createSubscription, fetchAlertDeliveries, fetchSubscriptions,
} from "../api/hotspots";
import { behaviorStyleOf } from "../data/behaviorStyle";
import { count } from "../data/format";

const STATUS_STYLE = {
  sent: { color: "#0F6B6E", label: "Sent" },
  suppressed: { color: "#9CA3AF", label: "Suppressed" },
  failed: { color: "#B31217", label: "Failed" },
};

export default function Alerts() {
  const [subscriptions, setSubscriptions] = useState([]);
  const [deliveries, setDeliveries] = useState([]);
  const [filter, setFilter] = useState("all");
  const [error, setError] = useState(null);
  const [form, setForm] = useState({
    label: "", channel: "whatsapp", destination: "",
    min_priority: 7, min_behavior: "Abnormal", region: "india",
    max_alerts_per_run: 10,
  });

  const load = useCallback(async () => {
    const [subs, log] = await Promise.all([
      fetchSubscriptions(), fetchAlertDeliveries(300),
    ]);
    setSubscriptions(subs);
    setDeliveries(log);
  }, []);

  useEffect(() => { load(); }, [load]);

  async function submit(event) {
    event.preventDefault();
    setError(null);
    const region = REGIONS.find((r) => r.id === form.region);
    try {
      await createSubscription({
        label: form.label || "Unnamed watch",
        channel: form.channel,
        destination: form.destination,
        min_priority: Number(form.min_priority),
        min_behavior: form.min_behavior,
        classifications: ["Industrial"],
        bbox: form.region === "india" ? null : region.bbox,
        max_alerts_per_run: Number(form.max_alerts_per_run),
      });
      setForm({ ...form, label: "", destination: "" });
      await load();
    } catch (err) {
      setError(err.message);
    }
  }

  const shown = deliveries.filter((d) => filter === "all" || d.status === filter);
  const sentCount = deliveries.filter((d) => d.status === "sent").length;

  return (
    <div className="min-h-screen bg-ivory p-8">
      <div className="flex justify-between items-start mb-6">
        <div>
          <h1 className="font-serif text-3xl text-teal font-bold">Alerts</h1>
          <p className="text-sm italic text-gray-500 mt-1">
            WhatsApp and SMS dispatch, with the suppression reasoning kept on record
          </p>
        </div>
        <div className="flex gap-4">
          <Link to="/" className="text-gold underline font-sans text-sm">Map</Link>
          <Link to="/list" className="text-gold underline font-sans text-sm">Rankings</Link>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-8">
        {/* --- subscriptions --- */}
        <div className="lg:col-span-1 space-y-6">
          <div>
            <h2 className="font-serif text-lg text-teal font-bold mb-2">Subscriptions</h2>
            {subscriptions.length === 0 ? (
              <p className="text-xs text-gray-500">
                No subscriptions yet. Alerts are evaluated automatically when an
                analysis run completes.
              </p>
            ) : (
              <ul className="space-y-2">
                {subscriptions.map((s) => (
                  <li key={s.id} className="border border-charcoal/15 rounded p-3">
                    <div className="flex justify-between items-start gap-2">
                      <span className="font-serif text-sm text-charcoal">{s.label}</span>
                      <span className="text-[10px] uppercase tracking-wide text-white
                                       px-1.5 py-0.5 rounded bg-teal">
                        {s.channel}
                      </span>
                    </div>
                    <div className="text-[11px] text-gray-500 mt-1 font-mono">
                      {s.destination}
                    </div>
                    <div className="text-[11px] text-gray-500 mt-1">
                      Priority &ge; {s.min_priority} &middot; {s.min_behavior} &middot;{" "}
                      max {s.max_alerts_per_run}/run
                    </div>
                    <div className="text-[11px] text-gray-400 mt-0.5">
                      {s.bbox ? `Geofenced [${s.bbox.join(", ")}]` : "All India"}
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </div>

          <form onSubmit={submit} className="border border-charcoal/15 rounded p-4 space-y-3">
            <h3 className="font-serif text-sm font-bold text-charcoal">New subscription</h3>

            <input required placeholder="Label, e.g. Gujarat corridor"
                   value={form.label} onChange={(e) => setForm({ ...form, label: e.target.value })}
                   className="w-full border border-charcoal/20 rounded px-2.5 py-1.5 text-sm bg-white" />

            <div className="grid grid-cols-2 gap-2">
              <select value={form.channel} onChange={(e) => setForm({ ...form, channel: e.target.value })}
                      className="border border-charcoal/20 rounded px-2.5 py-1.5 text-sm bg-white">
                <option value="whatsapp">WhatsApp</option>
                <option value="sms">SMS</option>
              </select>
              <input required placeholder="+91…" value={form.destination}
                     onChange={(e) => setForm({ ...form, destination: e.target.value })}
                     className="border border-charcoal/20 rounded px-2.5 py-1.5 text-sm bg-white" />
            </div>

            <select value={form.region} onChange={(e) => setForm({ ...form, region: e.target.value })}
                    className="w-full border border-charcoal/20 rounded px-2.5 py-1.5 text-sm bg-white">
              {REGIONS.map((r) => <option key={r.id} value={r.id}>{r.label}</option>)}
            </select>

            <div className="grid grid-cols-3 gap-2">
              <label className="text-[10px] uppercase tracking-wide text-gray-500">
                Min priority
                <input type="number" min="0" max="10" step="0.5" value={form.min_priority}
                       onChange={(e) => setForm({ ...form, min_priority: e.target.value })}
                       className="w-full border border-charcoal/20 rounded px-2 py-1.5 text-sm bg-white mt-1" />
              </label>
              <label className="text-[10px] uppercase tracking-wide text-gray-500">
                Behaviour
                <select value={form.min_behavior}
                        onChange={(e) => setForm({ ...form, min_behavior: e.target.value })}
                        className="w-full border border-charcoal/20 rounded px-2 py-1.5 text-sm bg-white mt-1">
                  <option>Abnormal</option><option>Elevated</option><option>Normal</option>
                </select>
              </label>
              <label className="text-[10px] uppercase tracking-wide text-gray-500">
                Max / run
                <input type="number" min="1" max="100" value={form.max_alerts_per_run}
                       onChange={(e) => setForm({ ...form, max_alerts_per_run: e.target.value })}
                       className="w-full border border-charcoal/20 rounded px-2 py-1.5 text-sm bg-white mt-1" />
              </label>
            </div>

            {error && <p className="text-xs text-red-700">{error}</p>}

            <button type="submit"
                    className="w-full bg-teal text-ivory py-2 rounded text-sm hover:bg-teal/90">
              Add subscription
            </button>
          </form>
        </div>

        {/* --- delivery log --- */}
        <div className="lg:col-span-2">
          <div className="flex justify-between items-end mb-2">
            <h2 className="font-serif text-lg text-teal font-bold">Delivery log</h2>
            <div className="flex gap-3 text-xs">
              {["all", "sent", "suppressed", "failed"].map((option) => (
                <button key={option} onClick={() => setFilter(option)}
                        className={filter === option ? "text-gold underline" : "text-gray-500 hover:text-gold"}>
                  {option}
                </button>
              ))}
            </div>
          </div>
          <p className="text-xs text-gray-500 mb-3">
            {count(deliveries.length)} decisions recorded &middot; {count(sentCount)} dispatched.
            Every suppression keeps its reason, so &ldquo;why was I not paged?&rdquo; is answerable.
          </p>

          {shown.length === 0 ? (
            <p className="text-sm text-gray-500 py-8">
              Nothing yet. Add a subscription, then run an analysis from the map.
            </p>
          ) : (
            <div className="space-y-1.5 max-h-[70vh] overflow-y-auto pr-1">
              {shown.slice(0, 200).map((d, i) => {
                const style = STATUS_STYLE[d.status] ?? STATUS_STYLE.suppressed;
                return (
                  <div key={`${d.event_id}-${i}`}
                       className="border border-charcoal/10 rounded px-3 py-2 flex gap-3 items-start">
                    <span className="text-[10px] text-white px-1.5 py-0.5 rounded shrink-0 mt-0.5"
                          style={{ background: style.color }}>
                      {style.label}
                    </span>
                    <div className="min-w-0 flex-1">
                      <div className="text-xs text-charcoal font-mono">
                        {d.event_id}
                        {d.severity && (
                          <span className="ml-2" style={{ color: behaviorStyleOf(d.severity).color }}>
                            {d.severity}
                          </span>
                        )}
                      </div>
                      {d.reason && (
                        <div className="text-[11px] text-gray-500 mt-0.5">{d.reason}</div>
                      )}
                      {d.status === "sent" && d.message && (
                        <pre className="text-[10px] text-charcoal/70 mt-1 whitespace-pre-wrap
                                        font-sans leading-snug border-l-2 border-teal/30 pl-2">
                          {d.message.split("\n").slice(0, 6).join("\n")}
                        </pre>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
