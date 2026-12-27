# Weather-Aware Truck Routing — Spotter Assessment

React + Django app that helps a truck driver pick the safest route based on
**weather, load weight, and travel time**.

Enter origin, destination, departure date/time and load weight → the app
generates **3 route options**, samples forecast weather at checkpoints every
**10 / 25 / 50 miles** (using the truck's estimated arrival time at each
checkpoint), scores risk with the spec's wind/rain/snow thresholds and load
rules, and recommends the route with the fewest Severe miles, then fewest
High miles, lowest average risk, and shortest travel time. All routes,
checkpoints, risk levels and ETAs are shown on a map, with a weather-risk
heatmap along the recommended corridor and a **0–48 hour forecast slider**.

## Stack & APIs (all free, no keys)

| Piece | Choice |
|---|---|
| Frontend | React + Vite, Leaflet + OpenStreetMap tiles |
| Backend | Django + Django REST Framework |
| Geocoding | Nominatim (OpenStreetMap) |
| Routing | OSRM (`alternatives=3`; via-point fallback when OSRM returns <3) |
| Weather | Open-Meteo hourly forecast (wind mph, rain mm→in/hr, snowfall cm→in/hr) |

## Run locally

Backend (terminal 1):
```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python manage.py runserver        # http://localhost:8000
```

Frontend (terminal 2):
```bash
cd frontend
npm install
npm run dev                                  # http://localhost:5173
```
Vite proxies `/api` to Django in dev. Try **Chicago, IL → Indianapolis, IN**,
load 35,000 lb, spacing 25 mi.

Tests (risk logic):
```bash
cd backend && .venv/bin/python -m pytest tests -q
```

## How it works

1. `POST /api/plan {origin, destination, departure, load_lb, spacing_miles}`
   geocodes both ends (or accepts `{lat, lon, label}` from autocomplete).
2. OSRM returns up to 3 routes; if it returns fewer (common on interstates),
   the backend requests detour routes via points offset either side of the
   midpoint so the driver always compares 3 options.
3. Each route polyline is walked by cumulative haversine distance; a
   checkpoint is emitted every `spacing_miles`. ETA at a checkpoint =
   departure + route duration × (distance fraction), i.e. constant average
   speed — a deliberate, documented simplification.
4. Weather for **all** checkpoints of all routes is fetched in **one batched
   Open-Meteo call**; each checkpoint uses the forecast hour nearest its ETA.
5. `routing/risk.py` (pure, unit-tested) applies the spec tables:
   wind <25/25–34/35–44/45–54/≥55 mph, rain <0.10/0.10–0.25/0.25–0.50/
   0.50–1.00/>1.00 in/hr, snow <0.5/0.5–1.0/1.0–2.0/2.0–3.0/>3.0 in/hr →
   Low/Moderate/High/Severe/No Travel, plus load rules (≥55 mph No Travel
   for any load; 45–54 mph + >30,000 lb No Travel; 35–44 mph + >40,000 lb
   Severe). Worst factor wins; load rules only raise risk.
6. Route summary = miles per risk band (each checkpoint owns the segment to
   the next checkpoint), average risk, worst level. Ranking follows the spec
   order exactly. The heatmap reuses the same weather batch: for each
   recommended-route checkpoint, risk at departure+0…48h drives the slider.

## Assumptions & trade-offs

- Constant average speed for checkpoint ETAs (no per-segment speed/traffic).
- Forecast hour nearest ETA; Open-Meteo rain/snowfall are hourly totals,
  treated as in/hr after unit conversion.
- Heatmap is rendered as translucent risk circles at corridor checkpoints
  (smooth enough, no extra tile service needed).
- No database needed: the API is stateless (SQLite in-memory only to satisfy
  Django). External API responses are cached in-process for 10 minutes.

## Deploy (instructions only — not yet deployed)

- **Backend** (Render/Railway/Fly): root `backend/`, build
  `pip install -r requirements.txt`, start
  `gunicorn config.wsgi --bind 0.0.0.0:$PORT`, env `DJANGO_DEBUG=0`,
  `DJANGO_SECRET_KEY=<random>`, `ALLOWED_HOSTS=<your-domain>`.
- **Frontend** (Vercel/Netlify): root `frontend/`, build `npm run build`,
  output `dist/`, env `VITE_API_BASE=https://<backend-domain>`.
- **GitHub**: `git init && git add . && git commit -m "Weather-aware truck routing"`
  then create a repo and push. `.gitignore` excludes `node_modules`, `.venv`,
  `dist`.

## Loom walkthrough script (5–10 min)

1. Problem + inputs (30s). 2. Plan Chicago→Indianapolis, 35,000 lb (1m).
3. Three routes, recommendation logic, risk bars (2m). 4. Click checkpoints:
ETA + weather + why that risk (1m). 5. Change load to 45,000 lb / spacing to
10 mi, show risk change (1m). 6. Heatmap slider 0–48h (1m). 7. Code tour:
`risk.py` + tests, batched weather call, OSRM fallback (2m). 8. Trade-offs.
