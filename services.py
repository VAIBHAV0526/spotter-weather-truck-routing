"""External free APIs: Nominatim geocoding, OSRM routing, Open-Meteo weather.
All calls server-side (keys not required); results cached in-process briefly."""
import math, time, urllib.parse, urllib.request, json
from datetime import datetime, timedelta, timezone

UA = {"User-Agent": "spotter-assessment/1.0 (take-home)"}
_cache = {}

def _get(url, ttl=600):
    now = time.time()
    if url in _cache and now - _cache[url][0] < ttl:
        return _cache[url][1]
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=25) as r:
        data = json.load(r)
    _cache[url] = (now, data)
    return data

def geocode(query):
    url = "https://nominatim.openstreetmap.org/search?" + urllib.parse.urlencode(
        {"q": query, "format": "json", "limit": 5})
    return [{"label": d["display_name"], "lat": float(d["lat"]), "lon": float(d["lon"])}
            for d in _get(url)]

def _osrm(points):
    coords = ";".join(f"{lon},{lat}" for lat, lon in points)
    url = (f"https://router.project-osrm.org/route/v1/driving/{coords}"
           "?alternatives=3&overview=full&geometries=geojson")
    data = _get(url)
    if data.get("code") != "Ok" or not data.get("routes"):
        raise ValueError("No driving route found between those places.")
    return data["routes"]

def get_routes(origin, destination):
    """Return up to 3 distinct routes. OSRM often returns 1 alternative on
    interstates, so fall back to via-point detours offset from the midpoint."""
    routes = _osrm([origin, destination])
    seen = {round(r["distance"] / 1000) for r in routes}
    if len(routes) < 3:
        (lat1, lon1), (lat2, lon2) = origin, destination
        mid = ((lat1 + lat2) / 2, (lon1 + lon2) / 2)
        # perpendicular offset ~12% of trip length, both sides
        dlat, dlon = lat2 - lat1, lon2 - lon1
        norm = math.hypot(dlat, dlon) or 1
        for sign in (1, -1):
            if len(routes) >= 3:
                break
            via = (mid[0] + sign * (-dlon / norm) * norm * 0.12,
                   mid[1] + sign * (dlat / norm) * norm * 0.12)
            try:
                alt = _osrm([origin, via, destination])[0]
            except Exception:
                continue
            if round(alt["distance"] / 1000) not in seen:
                routes.append(alt); seen.add(round(alt["distance"] / 1000))
    return routes[:3]

def haversine_miles(a, b):
    R = 3958.8
    p1, p2 = math.radians(a[0]), math.radians(b[0])
    dp, dl = math.radians(b[0] - a[0]), math.radians(b[1] - a[1])
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * R * math.asin(math.sqrt(h))

def sample_checkpoints(geometry_lonlat, spacing_miles, duration_s, departure):
    """Walk the polyline, emit a checkpoint every spacing_miles (plus start/end).
    ETA assumes constant average speed (duration scaled by distance fraction)."""
    pts = [(lat, lon) for lon, lat in geometry_lonlat]
    seg = [haversine_miles(pts[i], pts[i + 1]) for i in range(len(pts) - 1)]
    total = sum(seg) or 1
    targets = [0.0]
    d = spacing_miles
    while d < total:
        targets.append(d); d += spacing_miles
    targets.append(total)
    out, acc, idx = [], 0.0, 0
    for t in targets:
        while idx < len(seg) and acc + seg[idx] < t:
            acc += seg[idx]; idx += 1
        if idx >= len(seg):
            lat, lon = pts[-1]
        else:
            frac = (t - acc) / seg[idx] if seg[idx] else 0
            lat = pts[idx][0] + frac * (pts[idx + 1][0] - pts[idx][0])
            lon = pts[idx][1] + frac * (pts[idx + 1][1] - pts[idx][1])
        eta = departure + timedelta(seconds=duration_s * (t / total))
        out.append({"lat": round(lat, 5), "lon": round(lon, 5),
                    "miles_from_origin": round(t, 1), "eta": eta.isoformat()})
    for i, cp in enumerate(out):
        nxt = out[i + 1]["miles_from_origin"] if i + 1 < len(out) else cp["miles_from_origin"]
        cp["segment_miles"] = round(max(nxt - cp["miles_from_origin"], 0), 1)
    return out

def weather_for_points(points):
    """One batched Open-Meteo call for many points. Returns list of hourly dicts
    keyed by ISO hour (UTC): {wind_mph, rain_in_hr, snow_in_hr}."""
    if not points:
        return []
    lats = ",".join(str(p[0]) for p in points)
    lons = ",".join(str(p[1]) for p in points)
    url = ("https://api.open-meteo.com/v1/forecast?" + urllib.parse.urlencode({
        "latitude": lats, "longitude": lons,
        "hourly": "wind_speed_10m,rain,snowfall",
        "wind_speed_unit": "mph", "forecast_days": 4, "timezone": "UTC"}))
    data = _get(url)
    if isinstance(data, dict):
        data = [data]
    results = []
    for loc in data:
        h = loc["hourly"]; by_hour = {}
        for i, t in enumerate(h["time"]):
            by_hour[t] = {
                "wind_mph": h["wind_speed_10m"][i] or 0,
                "rain_in_hr": (h["rain"][i] or 0) / 25.4,      # mm -> in
                "snow_in_hr": (h["snowfall"][i] or 0) / 2.54,  # cm -> in
            }
        results.append(by_hour)
    return results

def weather_at(by_hour, when):
    """Nearest forecast hour; clamps to available range."""
    if not by_hour:
        return {"wind_mph": 0, "rain_in_hr": 0, "snow_in_hr": 0}
    key = when.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:00")
    if key in by_hour:
        return by_hour[key]
    keys = sorted(by_hour)
    return by_hour[keys[0] if key < keys[0] else keys[-1]]
