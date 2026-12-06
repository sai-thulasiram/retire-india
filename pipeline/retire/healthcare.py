"""Healthcare access from OpenStreetMap hospitals (Overpass API).

Run on a machine with internet: `python -m retire fetch-healthcare`.
OSM completeness varies by town, so the site labels this pillar
"hospitals mapped in OpenStreetMap", not a quality score. Next step: merge
NABH-accredited and PM-JAY empanelled lists and the ABDM facility registry.
"""
from __future__ import annotations

import json
import math
import time

import pandas as pd
import requests

from . import config

QUERY = """
[out:json][timeout:60];
(
  node["amenity"="hospital"](around:30000,{lat},{lon});
  way["amenity"="hospital"](around:30000,{lat},{lon});
  relation["amenity"="hospital"](around:30000,{lat},{lon});
);
out center tags;
"""


def haversine_km(a_lat, a_lon, b_lat, b_lon) -> float:
    r = 6371.0
    p1, p2 = math.radians(a_lat), math.radians(b_lat)
    dp, dl = p2 - p1, math.radians(b_lon - a_lon)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


def fetch_all(towns: pd.DataFrame, pause: float = 2.0) -> None:
    config.HEALTH_DIR.mkdir(parents=True, exist_ok=True)
    s = requests.Session()
    for t in towns.itertuples():
        path = config.HEALTH_DIR / f"{t.id}.json"
        if path.exists():
            continue
        try:
            r = s.post(config.OVERPASS_URL, data={"data": QUERY.format(lat=t.lat, lon=t.lon)}, timeout=90)
            r.raise_for_status()
            path.write_text(r.text)
        except Exception as e:
            print(f"healthcare: {t.id} failed: {e}")
        time.sleep(pause)


def indicators(towns: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for t in towns.itertuples():
        path = config.HEALTH_DIR / f"{t.id}.json"
        if not path.exists():
            continue
        els = json.loads(path.read_text()).get("elements", [])
        hosp = []
        for e in els:
            lat = e.get("lat") or (e.get("center") or {}).get("lat")
            lon = e.get("lon") or (e.get("center") or {}).get("lon")
            if lat is None:
                continue
            name = (e.get("tags") or {}).get("name")
            hosp.append({"name": name, "km": round(haversine_km(t.lat, t.lon, lat, lon), 1),
                         "lat": round(lat, 4), "lon": round(lon, 4)})
        hosp.sort(key=lambda h: h["km"])
        rows.append({
            "id": t.id,
            "hospitals_15km": sum(h["km"] <= 15 for h in hosp),
            "hospitals_30km": len(hosp),
            "nearest_km": hosp[0]["km"] if hosp else None,
            "nearby": [h for h in hosp if h["name"]][:12],
        })
    return pd.DataFrame(rows).set_index("id") if rows else pd.DataFrame()
