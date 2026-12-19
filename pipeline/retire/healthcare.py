"""Healthcare access from OpenStreetMap hospitals (Geofabrik India extract).

`python -m retire fetch-healthcare` filters every hospital out of the Geofabrik India extract
with osmium (falling back to tiled Overpass queries if osmium is missing), then measures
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

# Several public Overpass mirrors; requests rotate through them so one busy server is not fatal.
ENDPOINTS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
]
UA = {"User-Agent": "retirewhere.in data pipeline (github.com/sai-thulasiram/retire-india)"}
DERIVED = config.DATA / "derived" / "healthcare.json"
RAW = config.HEALTH_DIR / "india_hospitals.json"

# One India-wide request is too large for the public servers (HTTP 502), so India's bounding
# box is split into 5-degree tiles; each tile is a small, fast query. Sea-only tiles return empty.
TILE_DEG = 5.0
INDIA_BBOX = (6.0, 68.0, 37.5, 98.5)  # south, west, north, east
TILE_QUERY = """
[out:json][timeout:120];
( nwr["amenity"="hospital"]({s},{w},{n},{e}); nwr["healthcare"="hospital"]({s},{w},{n},{e}); );
out center tags;
"""


def tiles(bbox=INDIA_BBOX, step=TILE_DEG) -> list[tuple[float, float, float, float]]:
    s0, w0, n0, e0 = bbox
    out, lat = [], s0
    while lat < n0:
        lon = w0
        while lon < e0:
            out.append((lat, lon, min(lat + step, n0), min(lon + step, e0)))
            lon += step
        lat += step
    return out


def haversine_km(a_lat, a_lon, b_lat, b_lon) -> float:
    r = 6371.0
    p1, p2 = math.radians(a_lat), math.radians(b_lat)
    dp, dl = p2 - p1, math.radians(b_lon - a_lon)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


def _post(query: str, tries: int = 6, start: int = 0) -> list[dict]:
    last = None
    for attempt in range(tries):
        url = ENDPOINTS[(start + attempt) % len(ENDPOINTS)]
        try:
            r = requests.post(url, data={"data": query}, headers=UA, timeout=330)
            if r.status_code == 200 and r.text.lstrip().startswith("{"):
                return r.json().get("elements", [])
            last = f"HTTP {r.status_code}: {r.text[:120].strip()!r}"
        except requests.RequestException as e:
            last = str(e)
        print(f"healthcare: {url} attempt {attempt + 1} failed ({last}); retrying")
        time.sleep(min(15 * (attempt + 1), 60))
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


GEOFABRIK_URL = "https://download.geofabrik.de/asia/india-latest.osm.pbf"


def hospitals_from_geojsonseq(lines) -> list[dict]:
    """Parse `osmium export -f geojsonseq` output: points, or the centre of a building outline."""
    out, seen = [], set()
    for line in lines:
        line = line.strip().lstrip("\x1e")
        if not line:
            continue
        f = json.loads(line)
        if f.get("id") is not None:
            if f["id"] in seen:
                continue
            seen.add(f["id"])
        g, tags = f.get("geometry") or {}, f.get("properties") or {}
        c = g.get("coordinates")
        if not c:
            continue
        if g["type"] == "Point":
            pts = [c]
        elif g["type"] == "LineString":
            pts = c
        elif g["type"] == "Polygon":
            pts = c[0]
        elif g["type"] == "MultiPolygon":
            pts = c[0][0]
        else:
            continue
        if len(pts) > 1 and pts[0] == pts[-1]:
            pts = pts[:-1]  # closed ring repeats its first point
        lon = sum(p[0] for p in pts) / len(pts)
        lat = sum(p[1] for p in pts) / len(pts)
        out.append({"lat": round(lat, 5), "lon": round(lon, 5), "name": tags.get("name"),
                    "emergency": tags.get("emergency")})
    return out


def _from_geofabrik() -> list[dict]:
    """Download the daily OSM extract of India (~1.5 GB) and filter hospitals with osmium-tool.
    No shared query server is involved, so this does not fail when Overpass is overloaded."""
    import subprocess
    work = config.HEALTH_DIR
    work.mkdir(parents=True, exist_ok=True)
    pbf, sub, seq = work / "india.osm.pbf", work / "hospitals.osm.pbf", work / "hospitals.geojsonseq"
    print("healthcare: downloading Geofabrik India extract")
    subprocess.run(["curl", "-fsSL", "--retry", "3", "-o", str(pbf), GEOFABRIK_URL], check=True)
    subprocess.run(["osmium", "tags-filter", str(pbf), "nwr/amenity=hospital", "nwr/healthcare=hospital",
                    "-o", str(sub), "--overwrite"], check=True)
    subprocess.run(["osmium", "export", str(sub), "-f", "geojsonseq", "-o", str(seq), "--overwrite",
                    "--format-option", "print_record_separator=false", "--geometry-types", "point,polygon", "--add-unique-id", "type_id"],
                   check=True)
    pbf.unlink(missing_ok=True)
    with open(seq) as fh:
        return hospitals_from_geojsonseq(fh)


def _from_overpass() -> list[dict]:
    elements, grid = [], tiles()
    for i, (s, w, n, e) in enumerate(grid):
        got = _post(TILE_QUERY.format(s=s, w=w, n=n, e=e), start=i)
        elements += got
        print(f"healthcare: tile {i + 1}/{len(grid)} ({s},{w})-({n},{e}): {len(got)} elements")
        time.sleep(3)
    return hospitals_from(elements)


def fetch_all(towns: pd.DataFrame | None = None) -> None:
    """Get all hospitals in India (Geofabrik extract if osmium-tool is installed, otherwise
    Overpass tiles), then summarise per town. On any failure the committed summary is kept."""
    import shutil
    hosp = _from_geofabrik() if shutil.which("osmium") else _from_overpass()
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
