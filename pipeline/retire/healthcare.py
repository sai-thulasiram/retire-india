"""Healthcare access from OpenStreetMap hospitals (Overpass API).

`python -m retire fetch-healthcare` queries Overpass once per town (cached in
data/raw/healthcare/), then writes the compact result to data/derived/healthcare.json,
which is committed so every build and deploy keeps it. Runs in GitHub Actions,
which has open internet access (monthly, or on demand).

OSM completeness varies by town, so the site labels this pillar "hospitals mapped
in OpenStreetMap", not a quality score. Next: NABH-accredited and PM-JAY lists.
"""
from __future__ import annotations

import json
import math
import time
from datetime import date

import pandas as pd
import requests

from . import config

ENDPOINTS = ["https://overpass-api.de/api/interpreter", "https://overpass.kumi.systems/api/interpreter"]
DERIVED = config.DATA / "derived" / "healthcare.json"
QUERY = """
[out:json][timeout:90];
(
  nwr["amenity"="hospital"](around:30000,{lat},{lon});
  nwr["healthcare"="hospital"](around:30000,{lat},{lon});
);
out center tags;
"""


def haversine_km(a_lat, a_lon, b_lat, b_lon) -> float:
    r = 6371.0
    p1, p2 = math.radians(a_lat), math.radians(b_lat)
    dp, dl = p2 - p1, math.radians(b_lon - a_lon)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


def _query(session: requests.Session, lat: float, lon: float) -> str:
    q = QUERY.format(lat=lat, lon=lon)
    for attempt in range(6):
        url = ENDPOINTS[attempt % len(ENDPOINTS)]
        try:
            r = session.post(url, data={"data": q}, timeout=120,
                             headers={"User-Agent": "retirewhere.in data pipeline (github.com/sai-thulasiram/retire-india)"})
            if r.status_code == 200 and r.text.lstrip().startswith("{"):
                return r.text
            wait = 20 * (attempt + 1) if r.status_code in (429, 503, 504) else 5
        except requests.RequestException:
            wait = 10
        time.sleep(wait)
    raise RuntimeError("Overpass did not answer after 6 attempts")


def fetch_all(towns: pd.DataFrame, pause: float = 2.0) -> None:
    raw = config.HEALTH_DIR
    raw.mkdir(parents=True, exist_ok=True)
    s = requests.Session()
    failed = 0
    for t in towns.itertuples():
        path = raw / f"{t.id}.json"
        if path.exists():
            continue
        try:
            path.write_text(_query(s, t.lat, t.lon))
        except Exception as e:
            failed += 1
            print(f"healthcare: {t.id} failed: {e}")
        time.sleep(pause)
    summarise(towns)
    print(f"healthcare: done, {failed} towns failed")


def parse(text: str, lat: float, lon: float) -> dict:
    seen, hosp = set(), []
    for e in json.loads(text).get("elements", []):
        key = (e.get("type"), e.get("id"))
        if key in seen:
            continue
        seen.add(key)
        hlat = e.get("lat") or (e.get("center") or {}).get("lat")
        hlon = e.get("lon") or (e.get("center") or {}).get("lon")
        if hlat is None:
            continue
        tags = e.get("tags") or {}
        hosp.append({"name": tags.get("name"), "km": round(haversine_km(lat, lon, hlat, hlon), 1),
                     "beds": tags.get("beds"), "emergency": tags.get("emergency")})
    hosp.sort(key=lambda h: h["km"])
    return {
        "hospitals_15km": sum(h["km"] <= 15 for h in hosp),
        "hospitals_30km": len(hosp),
        "hospital_nearest_km": hosp[0]["km"] if hosp else None,
        "emergency_15km": sum(h["km"] <= 15 and h["emergency"] == "yes" for h in hosp),
        "nearby": [{"name": h["name"], "km": h["km"]} for h in hosp if h["name"]][:8],
    }


def summarise(towns: pd.DataFrame) -> None:
    out = {}
    for t in towns.itertuples():
        path = config.HEALTH_DIR / f"{t.id}.json"
        if path.exists():
            out[t.id] = parse(path.read_text(), t.lat, t.lon)
    if out:
        DERIVED.parent.mkdir(parents=True, exist_ok=True)
        DERIVED.write_text(json.dumps({"as_of": date.today().isoformat(), "towns": out}, ensure_ascii=False, indent=0))


def indicators(towns: pd.DataFrame) -> pd.DataFrame:
    if not DERIVED.exists():
        return pd.DataFrame()
    d = json.loads(DERIVED.read_text())
    rows = [{"id": tid, **v, "health_as_of": d["as_of"]} for tid, v in d["towns"].items() if tid in set(towns.id)]
    return pd.DataFrame(rows).set_index("id") if rows else pd.DataFrame()
