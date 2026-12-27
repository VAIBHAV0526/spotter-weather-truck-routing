"""Pure weather-risk logic from the Spotter spec. No I/O, fully unit-tested."""
LEVELS = ["Low", "Moderate", "High", "Severe", "No Travel"]
SCORE = {name: i for i, name in enumerate(LEVELS)}

def _band(value, cuts):
    for i, cut in enumerate(cuts):
        if value < cut:
            return i
    return len(cuts)

def wind_level(mph):   return _band(mph, [25, 35, 45, 55])
def rain_level(in_hr): return _band(in_hr, [0.10, 0.25, 0.50, 1.00])
def snow_level(in_hr): return _band(in_hr, [0.5, 1.0, 2.0, 3.0])

def assess(wind_mph=0.0, rain_in_hr=0.0, snow_in_hr=0.0, load_lb=0):
    """Return dict(level, score, reasons). Load rules can only raise risk."""
    parts = {"wind": wind_level(wind_mph), "rain": rain_level(rain_in_hr),
             "snow": snow_level(snow_in_hr)}
    score = max(parts.values())
    reasons = [f"{k} is {LEVELS[v]}" for k, v in parts.items() if v == score and v > 0]
    # Load rules (spec)
    if wind_mph >= 55:
        score = 4; reasons.append("wind >=55 mph: No Travel for any load")
    elif 45 <= wind_mph < 55 and load_lb > 30000:
        score = 4; reasons.append("wind 45-54 mph with load >30,000 lb: No Travel")
    elif 35 <= wind_mph < 45 and load_lb > 40000 and score < 3:
        score = 3; reasons.append("wind 35-44 mph with load >40,000 lb: Severe")
    return {"level": LEVELS[score], "score": score, "reasons": reasons or ["conditions are Low risk"]}

def route_summary(checkpoints, spacing_miles):
    """Miles in each risk band: each checkpoint represents one spacing segment
    (last checkpoint represents the remainder, handled by caller via weight)."""
    miles = {name: 0.0 for name in LEVELS}
    weighted = 0.0; total = 0.0
    for cp in checkpoints:
        w = cp.get("segment_miles", spacing_miles)
        miles[cp["risk"]["level"]] += w
        weighted += cp["risk"]["score"] * w; total += w
    return {"miles_by_risk": {k: round(v, 1) for k, v in miles.items()},
            "avg_risk_score": round(weighted / total, 3) if total else 0,
            "worst_level": LEVELS[max((c["risk"]["score"] for c in checkpoints), default=0)]}

def rank_key(route):
    """Spec order: fewest Severe(+No Travel) miles, fewest High, lowest avg, fastest."""
    m = route["summary"]["miles_by_risk"]
    return (m["Severe"] + m["No Travel"], m["High"],
            route["summary"]["avg_risk_score"], route["duration_s"])
