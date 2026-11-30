# Prototype Walkthrough

**GeoSentinel** · SIH 2026 · PS 26162 · Team Kernel Crew (141733)

A complete run of the system, captured from the running prototype. Every
screenshot in `docs/screenshots/` was taken by driving the real UI in a
browser against the real backend — no mockups.

> **The whole system runs with no API key and no internet.** The bundled
> dataset is 13,609 genuine NASA FIRMS VIIRS detections over India,
> January 2024 — the same data the classifier was validated against, so a
> demo reproduces the published numbers exactly.

---

## Setup

```bash
# Terminal 1
cd backend
pip install -r requirements.txt
uvicorn app.main:app --reload

# Terminal 2
cd frontend
npm install
npm run dev
```

No `.env` is required. A MapTiler key adds satellite imagery; without one
the map renders a schematic basemap and says so. A FIRMS key enables live
queries; without one the bundled dataset is used.

---

## 1. Cold start — an honest empty state

![Dashboard, demonstration data](screenshots/01_dashboard_demo.png)

No analysis has run, so the dashboard shows clearly-labelled demonstration
data. It never presents fabricated numbers as satellite output.

## 2. Run controls

![Run panel](screenshots/02_run_panel.png)

Source, region and date range. The bundled dataset is selected by default
and states exactly what it contains; live FIRMS is greyed out with the
reason. The window defaults to the second half of the month so the first
half becomes the **site baseline** — which is what makes growth trend and
site-relative deviation computable.

## 3. Live results

![Dashboard, live results](screenshots/03_dashboard_live.png)

6,431 detections clustered into 2,708 events in roughly 17 seconds.
Classification counts populate the filter panel; the watchlist ranks by
the composite priority score with the deciding evidence under each entry.

Markers are capped at the top 300 by priority — a nationwide month would
otherwise render an unreadable blob — and the cap is stated on screen.

## 4. One event, explained

![Event selected](screenshots/04_event_selected.png)

Selecting a watchlist entry flies the map to it and opens the evidence
chain: why it was classified this way, and why its behaviour was flagged.

## 5. Density across the country

![Density heatmap](screenshots/05_density_heatmap.png)

The heatmap covers all 2,708 events. The Punjab–Haryana stubble belt, the
Odisha–Jharkhand steel corridor and the Gujarat industrial belt are all
visible as distinct concentrations.

## 6. Priority rankings

![Priority rankings](screenshots/06_priority_rankings.png)

The full set, filterable by source type and behaviour, with subtype,
population exposed, active nights, growth trend and registration status.

## 7. Event detail

![Event detail](screenshots/07_event_detail.png)

Classification evidence, behavioural assessment, the weighted priority
breakdown, the complete observation record, and radiative power plotted
over the nights the source was **actually detected** — gaps included.
Nothing on this page is interpolated.

## 8. Alerts

![Alerts](screenshots/08_alerts.png)

Subscriptions with geofence, severity and priority thresholds, and a
per-run budget. The delivery log records every decision — dispatched and
suppressed — with the reason, so *"why was I not paged?"* is answerable.

Alerts dispatch automatically when a run completes.

---

## What a judge can verify in two minutes

| Claim | How to check it live |
|---|---|
| Real satellite data | `GET /api/v1/analysis/sample-coverage` — 13,609 detections, Jan 2024 |
| Classification is evidence-based | Open any event; every call carries its reasoning |
| Population is real | Compare an event near Mumbai against one in Rajasthan |
| Anomaly is site-relative | Detail page states "this site's own N-night median" |
| Alerts are de-duplicated | Re-run the analysis; the delivery log shows cool-down suppressions |
| The numbers reproduce | `python scripts/validate_against_firms_type.py` |

## Reproducing these screenshots

```bash
cd backend && python scripts/live_audit.py    # 42 end-to-end checks
```
