"""Climate pillar from Open-Meteo's historical (ERA5) API.

Run on a machine with internet: `python -m retire fetch-climate`.
Results are cached per town in data/raw/climate/<id>.json, so reruns are cheap.
"""
from __future__ import annotations

import json
import time

import pandas as pd
import requests

from . import config

YEARS = (2016, 2025)  # ten full years
DAILY = "temperature_2m_max,temperature_2m_min,relative_humidity_2m_mean,precipitation_sum"


def fetch_one(town_id: str, lat: float, lon: float, session: requests.Session) -> dict:
    path = config.CLIMATE_DIR / f"{town_id}.json"
    if path.exists():
        return json.loads(path.read_text())
    params = {
        "latitude": lat, "longitude": lon,
        "start_date": f"{YEARS[0]}-01-01", "end_date": f"{YEARS[1]}-12-31",
        "daily": DAILY, "timezone": "Asia/Kolkata",
    }
    r = session.get(config.OPEN_METEO_ARCHIVE, params=params, timeout=60)
    r.raise_for_status()
    data = r.json()
    config.CLIMATE_DIR.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data))
    return data


def fetch_all(towns: pd.DataFrame, pause: float = 1.0) -> None:
    s = requests.Session()
    for t in towns.itertuples():
        try:
            fetch_one(t.id, t.lat, t.lon, s)
        except Exception as e:  # keep going; the validator reports gaps
            print(f"climate: {t.id} failed: {e}")
        time.sleep(pause)  # be polite to the free API


def indicators(towns: pd.DataFrame) -> pd.DataFrame:
    rows = []
    n_years = YEARS[1] - YEARS[0] + 1
    for t in towns.itertuples():
        path = config.CLIMATE_DIR / f"{t.id}.json"
        if not path.exists():
            continue
        d = pd.DataFrame(json.loads(path.read_text())["daily"])
        d["time"] = pd.to_datetime(d["time"])
        d["m"] = d.time.dt.month
        tmax, tmin, rh = d.temperature_2m_max, d.temperature_2m_min, d.relative_humidity_2m_mean
        mon = d.groupby("m").agg(tmax=("temperature_2m_max", "mean"), tmin=("temperature_2m_min", "mean"),
                                 rain=("precipitation_sum", "sum"))
        rows.append({
            "id": t.id,
            "hot_days": round(float((tmax >= 38).sum()) / n_years),
            "muggy_days": round(float(((rh >= 80) & (tmax >= 30)).sum()) / n_years),
            "cold_nights": round(float((tmin <= 8).sum()) / n_years),
            "rain_mm": round(float(d.precipitation_sum.sum()) / n_years),
            "tmax_monthly": [round(v, 1) for v in mon.tmax],
            "tmin_monthly": [round(v, 1) for v in mon.tmin],
        })
    return pd.DataFrame(rows).set_index("id") if rows else pd.DataFrame()
