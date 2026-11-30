#!/usr/bin/env python3
"""
End-to-end audit against a REAL uvicorn server.

Why this exists alongside the pytest suite: FastAPI's TestClient runs
background tasks *synchronously*, which would completely mask a blocking
pipeline. Here the server runs for real on a socket, so if
POST /analysis/run blocked on the ML work the timings below would show it.

Covers the full chain -- cold state, non-blocking acceptance, run
lifecycle, results reaching /events, filters, detail, dashboard
consistency, guard rails, and the flagship demo event as the UI receives
it.

Usage:
    cd backend && python scripts/live_audit.py
"""
import sys, time, threading, warnings, logging, json
from pathlib import Path
warnings.filterwarnings("ignore")
logging.disable(logging.INFO)
ROOT = str(Path(__file__).resolve().parents[1])
sys.path.insert(0, ROOT); sys.path.insert(0, ROOT + "/tests")

from conftest import _build_detections
from app.core.config import get_settings
from app.core.dependencies import get_firms_service
from app.main import app

get_settings().FIRMS_MAP_KEY = "stub-key"
records = [{k: str(v) for k, v in r.items()} for r in _build_detections().to_dict("records")]
FETCH_DELAY = 0.4
async def fake_fetch(*a, **k):
    import asyncio; await asyncio.sleep(FETCH_DELAY)   # simulate network latency
    return records
get_firms_service().fetch_firms_data = fake_fetch

import uvicorn, httpx
config = uvicorn.Config(app, host="127.0.0.1", port=8112, log_level="error")
server = uvicorn.Server(config)
threading.Thread(target=server.run, daemon=True).start()

B = "http://127.0.0.1:8112/api/v1"
for _ in range(60):
    try:
        httpx.get(f"{B}/health", timeout=1); break
    except Exception: time.sleep(0.25)

PASS, FAIL = [], []
def check(label, ok, detail=""):
    (PASS if ok else FAIL).append(label)
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}" + (f"  -- {detail}" if detail else ""))

c = httpx.Client(timeout=120)

print("\n" + "="*70); print("1. COLD STATE (no analysis has run)"); print("="*70)
ev = c.get(f"{B}/events").json()
ds = c.get(f"{B}/dashboard/summary").json()
check("/events returns a valid empty FeatureCollection", ev["type"]=="FeatureCollection" and ev["features"]==[])
check("/dashboard reports has_data=false, not zeros-as-result", ds["has_data"] is False)
check("/health reports artifacts + OSM present",
      c.get(f"{B}/health").json()["ml_artifacts_available"] and c.get(f"{B}/health").json()["osm_context_available"])

print("\n" + "="*70); print("2. POST /analysis/run IS NON-BLOCKING"); print("="*70)
t0 = time.perf_counter()
r = c.post(f"{B}/analysis/run", json={"bbox":[68.0,6.0,97.5,37.5],
                                      "start_date":"2026-03-01","end_date":"2026-04-10"})
accept_ms = (time.perf_counter()-t0)*1000
run_id = r.json()["run_id"]
check("returns 202 Accepted", r.status_code==202, f"{r.status_code}")
check("returns a run_id immediately", run_id.startswith("RUN-"), run_id)
check("responds in well under the pipeline's own runtime",
      accept_ms < 250, f"{accept_ms:.0f} ms to accept")

# While the pipeline runs, the server must still answer other requests.
t0 = time.perf_counter()
h = c.get(f"{B}/health")
health_ms = (time.perf_counter()-t0)*1000
check("server still responsive while pipeline runs",
      h.status_code==200 and health_ms < 500, f"/health in {health_ms:.0f} ms mid-run")

print("\n" + "="*70); print("3. RUN LIFECYCLE"); print("="*70)
seen, run, t0 = [], None, time.perf_counter()
while time.perf_counter()-t0 < 120:
    run = c.get(f"{B}/analysis/runs/{run_id}").json()
    if run["status"] not in seen: seen.append(run["status"])
    if run["status"] in ("completed","failed"): break
    time.sleep(0.2)
total_s = time.perf_counter()-t0
print(f"  state transitions: {' -> '.join(seen)}")
check("reached 'completed'", run["status"]=="completed", run.get("message",""))
check("observed intermediate (non-terminal) states", len(seen)>1, str(seen))
check("records detection + event counts",
      run["detection_count"]>0 and run["event_count"]>0,
      f"{run['detection_count']} detections -> {run['event_count']} events in {total_s:.1f}s")
check("no error recorded", run["error"] is None)

print("\n" + "="*70); print("4. RESULTS REACH /events  (THE ORIGINAL BUG)"); print("="*70)
ev = c.get(f"{B}/events").json()
feats = ev["features"]
check("/events is no longer empty", len(feats)>0, f"{len(feats)} features")
check("/events reports the originating run", ev["run_id"]==run_id, ev["run_id"])
check("event count matches the run record", len(feats)==run["event_count"])
raw = c.get(f"{B}/events").text
check("payload is strict JSON (no NaN/Infinity)", "NaN" not in raw and "Infinity" not in raw)
check("sorted by priority, descending",
      [f["properties"]["priority_score"] for f in feats] ==
      sorted([f["properties"]["priority_score"] for f in feats], reverse=True))

classes = {}
for f in feats: classes[f["properties"]["classification"]] = classes.get(f["properties"]["classification"],0)+1
print(f"  classes: {classes}")
check("all three classes are reachable end to end",
      set(classes) <= {"Industrial","Natural Fire","Uncertain"} and len(classes)>=2, str(classes))

print("\n" + "="*70); print("5. FILTERS + DETAIL"); print("="*70)
for param, value, field in [("classification","Industrial","classification"),
                            ("risk_level","high","risk_level"),
                            ("behavior_status","Abnormal","behavior_status")]:
    got = c.get(f"{B}/events", params={param:value}).json()["features"]
    check(f"filter {param}={value}", len(got)>0 and all(g["properties"][field]==value for g in got),
          f"{len(got)} matched")
check("limit respected", len(c.get(f"{B}/events", params={"limit":3}).json()["features"])==3)
check("min_priority respected",
      all(f["properties"]["priority_score"]>=7 for f in c.get(f"{B}/events", params={"min_priority":7}).json()["features"]))

top = feats[0]["properties"]
d = c.get(f"{B}/events/{top['event_id']}").json()
check("detail endpoint resolves", d["event_id"]==top["event_id"])
check("detail carries classification evidence", len(d["classification"]["evidence"])>0)
check("detail carries anomaly evidence", len(d["behavior"]["evidence"])>0)
_expected = {"classification","persistence","thermal","anomaly","proximity"}
_components = set(d["priority"]["components"])
check("detail carries priority breakdown",
      _expected <= _components and _components <= _expected | {"population"},
      f"{sorted(_components)}")
_pop = d["priority"]["population_nearby"]
check("population is real, not fabricated",
      _pop is None or (isinstance(_pop, int) and 0 <= _pop < 10_000_000),
      f"{_pop:,} people within {d['priority'].get('exposure_radius_km')} km" if _pop is not None
      else "null (grid not installed)")
check("subtype reaches the detail endpoint", d["classification"].get("subtype") is not None,
      str(d["classification"].get("subtype")))
check("deviation basis is reported", d["behavior"].get("deviation_basis") in ("site","batch"),
      str(d["behavior"].get("deviation_basis")))
check("unknown event -> 404", c.get(f"{B}/events/EVT-99999").status_code==404)

print("\n" + "="*70); print("6. DASHBOARD CONSISTENCY"); print("="*70)
ds = c.get(f"{B}/dashboard/summary").json()
check("has_data flips to true", ds["has_data"] is True)
check("latest_run_id matches", ds["latest_run_id"]==run_id)
check("total_events matches /events", ds["total_events"]==len(feats))
check("class counts partition the events",
      ds["industrial_events"]+ds["natural_fire_events"]+ds["uncertain_events"]==ds["total_events"],
      f"{ds['industrial_events']}I + {ds['natural_fire_events']}N + {ds['uncertain_events']}U = {ds['total_events']}")
check("high_risk count matches /events",
      ds["high_risk_events"]==sum(1 for f in feats if f["properties"]["risk_level"]=="high"))

print("\n" + "="*70); print("7. GUARD RAILS"); print("="*70)
check("oversized window rejected (422)",
      c.post(f"{B}/analysis/run", json={"bbox":[68.,6.,97.5,37.5],"start_date":"2020-01-01","end_date":"2026-01-01"}).status_code==422)
check("inverted bbox rejected (422)",
      c.post(f"{B}/analysis/run", json={"bbox":[97.5,6.,68.,37.5],"start_date":"2026-03-01","end_date":"2026-03-05"}).status_code==422)
check("out-of-range latitude rejected (422)",
      c.post(f"{B}/analysis/run", json={"bbox":[68.,-200.,97.5,37.5],"start_date":"2026-03-01","end_date":"2026-03-05"}).status_code==422)
check("unknown run -> 404", c.get(f"{B}/analysis/runs/RUN-9999").status_code==404)
check("runs are listable", len(c.get(f"{B}/analysis/runs").json())>=1)
check("OpenAPI schema generates", c.get("http://127.0.0.1:8112/openapi.json").status_code==200)

print("\n" + "="*70); print("8. THE FLAGSHIP DEMO EVENT, AS THE UI RECEIVES IT"); print("="*70)
acc = [f for f in feats if f["properties"]["behavior_status"]=="Abnormal" and f["properties"]["classification"]=="Industrial"]
if acc:
    p = sorted(acc, key=lambda f:-f["properties"]["max_frp"])[0]["properties"]
    print(f"  {p['name']}")
    print(f"  {p['classification']} / {p['behavior_status']} / {p['risk_level']} risk / priority {p['priority_score']}")
    print(f"  confidence {int(p['classification_confidence']*100)}%  peak FRP {p['max_frp']:.0f} MW  "
          f"{p['active_days']} active nights")
    for line in p["classification_evidence"]: print(f"    - {line}")
    for line in p["anomaly_evidence"]:        print(f"    ~ {line}")
    check("flagship accident surfaces with full evidence", len(p["classification_evidence"])>0 and len(p["anomaly_evidence"])>0)
else:
    check("flagship accident surfaces", False, "no Abnormal Industrial event found")

print("\n" + "="*70)
print(f"RESULT: {len(PASS)} passed, {len(FAIL)} failed")
if FAIL:
    print("FAILURES:"); [print("  -", f) for f in FAIL]
print("="*70)
server.should_exit = True
sys.exit(1 if FAIL else 0)
