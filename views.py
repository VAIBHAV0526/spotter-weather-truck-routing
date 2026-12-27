import json
from datetime import datetime, timedelta, timezone
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from . import services
from .risk import assess, route_summary, rank_key

def health(request):
    return JsonResponse({"status": "ok"})

def geocode_view(request):
    q = request.GET.get("q", "").strip()
    if len(q) < 2:
        return JsonResponse({"results": []})
    try:
        return JsonResponse({"results": services.geocode(q)})
    except Exception as e:
        return JsonResponse({"error": f"Geocoding failed: {e}"}, status=502)

def _resolve(place):
    """Accept {lat,lon,label} or a free-text string."""
    if isinstance(place, dict) and "lat" in place:
        return (float(place["lat"]), float(place["lon"])), place.get("label", "")
    results = services.geocode(str(place))
    if not results:
        raise ValueError(f"Could not find place: {place}")
    r = results[0]
    return (r["lat"], r["lon"]), r["label"]

@csrf_exempt
def plan(request):
    if request.method != "POST":
        return JsonResponse({"error": "POST only"}, status=405)
    try:
        body = json.loads(request.body or "{}")
        origin, origin_label = _resolve(body["origin"])
        dest, dest_label = _resolve(body["destination"])
        departure = datetime.fromisoformat(body["departure"].replace("Z", "+00:00"))
        if departure.tzinfo is None:
            departure = departure.replace(tzinfo=timezone.utc)
        load_lb = float(body.get("load_lb") or 0)
        spacing = float(body.get("spacing_miles") or 25)
        if spacing not in (10, 25, 50):
            return JsonResponse({"error": "spacing_miles must be 10, 25 or 50"}, status=400)
        raw_routes = services.get_routes(origin, dest)
    except (KeyError, ValueError) as e:
        return JsonResponse({"error": str(e)}, status=400)
    except Exception as e:
        return JsonResponse({"error": f"Routing failed: {e}"}, status=502)

    # Sample checkpoints for every route, then ONE batched weather call.
    per_route = []
    all_points = []
    for r in raw_routes:
        cps = services.sample_checkpoints(r["geometry"]["coordinates"], spacing,
                                          r["duration"], departure)
        per_route.append(cps)
        all_points += [(c["lat"], c["lon"]) for c in cps]
    try:
        weather = services.weather_for_points(all_points)
    except Exception as e:
        return JsonResponse({"error": f"Weather failed: {e}"}, status=502)

    routes, offset = [], 0
    for i, (r, cps) in enumerate(zip(raw_routes, per_route)):
        for j, cp in enumerate(cps):
            eta = datetime.fromisoformat(cp["eta"])
            w = services.weather_at(weather[offset + j], eta)
            cp["weather"] = {k: round(v, 3) for k, v in w.items()}
            cp["risk"] = assess(w["wind_mph"], w["rain_in_hr"], w["snow_in_hr"], load_lb)
        offset += len(cps)
        routes.append({
            "id": i, "distance_miles": round(r["distance"] / 1609.34, 1),
            "duration_s": round(r["duration"]),
            "eta": (departure + timedelta(seconds=r["duration"])).isoformat(),
            "geometry": r["geometry"]["coordinates"],  # [lon,lat] pairs
            "checkpoints": cps, "summary": route_summary(cps, spacing),
        })
    ranked = sorted(routes, key=rank_key)
    recommended_id = ranked[0]["id"]
    for r in routes:
        r["recommended"] = r["id"] == recommended_id

    # Heatmap corridor: recommended-route checkpoints, risk for departure+0..48h.
    rec = next(r for r in routes if r["recommended"])
    rec_offset = sum(len(per_route[k]) for k in range(rec["id"]))
    heatmap = []
    for j, cp in enumerate(rec["checkpoints"]):
        hourly = []
        for h in range(49):
            w = services.weather_at(weather[rec_offset + j], departure + timedelta(hours=h))
            hourly.append(assess(w["wind_mph"], w["rain_in_hr"], w["snow_in_hr"], load_lb)["score"])
        heatmap.append({"lat": cp["lat"], "lon": cp["lon"], "hourly_risk": hourly})

    return JsonResponse({
        "origin": {"lat": origin[0], "lon": origin[1], "label": origin_label},
        "destination": {"lat": dest[0], "lon": dest[1], "label": dest_label},
        "departure": departure.isoformat(), "load_lb": load_lb,
        "spacing_miles": spacing, "routes": routes,
        "recommended_route_id": recommended_id, "heatmap": heatmap,
        "recommendation_reason": (
            f"Route {recommended_id + 1}: fewest Severe/No-Travel miles "
            f"({rec['summary']['miles_by_risk']['Severe'] + rec['summary']['miles_by_risk']['No Travel']} mi), "
            f"then fewest High miles, lowest average risk, shortest time."),
    })
