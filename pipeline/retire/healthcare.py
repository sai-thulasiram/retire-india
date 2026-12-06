"""Healthcare access from OpenStreetMap hospitals (Overpass API).

`python -m retire fetch-healthcare` downloads every hospital in India in ONE Overpass
request (falling back to a few regional boxes if the service is busy), then measures
distances to each town locally. The compact result goes to data/derived/healthcare.json,
which is committed so every build and deploy keeps it. Runs in GitHub Actions
(monthly, or on demand), which has open internet access.

OSM completeness varies by town, so the site labels this pillar "hospitals mapped in
OpenStreetMap", not a quality score. Next: NABH-accredited and PM-JAY lists.
"""
from __future__ import annotations

import json
import math
import time
from datetime import date

import numpy as np
import pandas as pd
import requests

from . import config

ENDPOINTS = ["https://overpass-api.de/api/interpreter", "https://overpass.kumi.systems/api/interpreter"]
UA = {"User-Agent": "retirewhere.in data pipeline (github.com/sai-thulasiram/retire-india)"}
DERIVED = config.DATA / "derived" / "healthcare.json"
RAW = config.HEALTH_DIR / "india_hospitals.json"

INDIA_QUERY = """
[out:json][timeout:300][maxsize:536870912];
area["ISO3166-1"="IN"][admin_level=2]->.in;
( nwr["amenity"="hospital"](area.in); nwr["healthcare"="hospital"](area.in); );
out center tags;
"""
# Fallback: four boxes covering India (south, east, west, north), smaller answers per request.
BOXES = [(6.0, 68.0, 20.0, 98.5), (20.0, 82.0, 29.5, 98.5), (20.0, 68.0, 29.5, 82.0), (29.5, 68.0, 37.5, 98.5)]
BOX_QUERY = """
[out:json][timeout:180];
( nwr["amenity"="hospital"]({s},{w},{n},{e}); nwr["healthcare"="hospital"]({s},{w},{n},{e}); );
out center tags;
"""


def haversine_km(a_lat, a_lon, b_lat, b_lon) -> float:
    r = 6371.0
    p1, p2 = math.radians(a_lat), math.radians(b_lat)
    dp, dl = p2 - p1, math.radians(b_lon - a_lon)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


def _post(query: str, tries: int = 4) -> list[dict]:
    last = None
    for attempt in range(tries):
        url = ENDPOINTS[attempt % len(ENDPOINTS)]
        try:
            r = requests.post(url, data={"data": query}, headers=UA, timeout=330)
            if r.status_code == 200 and r.text.lstrip().startswith("{"):
                return r.json().get("elements", [])
            last = f"HTTP {r.status_code}"
        except requests.RequestException as e:
            last = str(e)
        print(f"healthcare: {url} attempt {attempt + 1} failed ({last}); retrying")
        time.sleep(30 * (attempt + 1))
    raise RuntimeError(f"Overpass failed: {last}")


def hospitals_from(elements: list[dict]) -> list[dict]:
    seen, out = set(), []
    for e in elements:
        key = (e.get("type"), e.get("id"))
        if key in seen:
            continue
        seen.add(key)
        lat = e.get("lat") or (e.get("center") or {}).get("lat")
        lon = e.get("lon") or (e.get("center") or {}).get("lon")
        if lat is None or lon is None:
            continue
        tags = e.get("tags") or {}
        out.append({"lat": lat, "lon": lon, "name": tags.get("name"), "emergency": tags.get("emergency")})
    return out


def fetch_all(towns: pd.DataFrame | None = None) -> None:
    """Download all hospitals in India (one request, or four boxes), then summarise per town."""
    try:
        elements = _post(INDIA_QUERY, tries=2)
    except RuntimeError as e:
        print(f"healthcare: India-wide query failed ({e}); trying four regional boxes")
        elements = []
        for s, w, n, e_ in BOXES:
            elements += _post(BOX_QUERY.format(s=s, w=w, n=n, e=e_))
            time.sleep(10)
    hosp = hospitals_from(elements)
    if len(hosp) < 1000:  # India has tens of thousands mapped; fewer means a truncated answer
        raise RuntimeError(f"only {len(hosp)} hospitals returned; refusing to overwrite data")
    config.HEALTH_DIR.mkdir(parents=True, exist_ok=True)
    RAW.write_text(json.dumps(hosp))
    print(f"healthcare: {len(hosp)} hospitals downloaded")
    if towns is not None:
        summarise(towns, hosp)


def per_town(lat: float, lon: float, hosp: list[dict], H: np.ndarray) -> dict:
    """H: array of [lat, lon] in radians for all hospitals."""
    la, lo = math.radians(lat), math.radians(lon)
    dlat, dlon = H[:, 0] - la, H[:, 1] - lo
    a = np.sin(dlat / 2) ** 2 + math.cos(la) * np.cos(H[:, 0]) * np.sin(dlon / 2) ** 2
    km = 2 * 6371.0 * np.arcsin(np.sqrt(a))
    idx = np.where(km <= 30)[0]
    idx = idx[np.argsort(km[idx])]
    near = [hosp[i] for i in idx]
    return {
        "hospitals_15km": int((km <= 15).sum()),
        "hospitals_30km": int(len(idx)),
        "hospital_nearest_km": round(float(km.min()), 1) if len(km) else None,
        "emergency_15km": int(sum(1 for i in idx if km[i] <= 15 and hosp[i]["emergency"] == "yes")),
        "nearby": [{"name": hosp[i]["name"], "km": round(float(km[i]), 1)} for i in idx if hosp[i]["name"]][:8],
    }


def summarise(towns: pd.DataFrame, hosp: list[dict] | None = None) -> None:
    hosp = hosp if hosp is not None else json.loads(RAW.read_text())
    H = np.radians(np.array([[h["lat"], h["lon"]] for h in hosp], dtype=float))
    out = {t.id: per_town(t.lat, t.lon, hosp, H) for t in towns.itertuples()}
    DERIVED.parent.mkdir(parents=True, exist_ok=True)
    DERIVED.write_text(json.dumps({"as_of": date.today().isoformat(), "hospitals_in_india": len(hosp),
                                   "towns": out}, ensure_ascii=False, indent=0))
    print(f"healthcare: summarised {len(out)} towns")


def indicators(towns: pd.DataFrame) -> pd.DataFrame:
    if not DERIVED.exists():
        return pd.DataFrame()
    d = json.loads(DERIVED.read_text())
    ids = set(towns.id)
    rows = [{"id": tid, **v, "health_as_of": d["as_of"]} for tid, v in d["towns"].items() if tid in ids]
    return pd.DataFrame(rows).set_index("id") if rows else pd.DataFrame()
