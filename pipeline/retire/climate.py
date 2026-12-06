"""Climate pillar from Open-Meteo's historical weather API (2024-2025 daily data).

Open-Meteo's free tier weighs a request by its length: two years of daily data for one
town counts as ~53 calls, against limits of 600/minute, 5,000/hour and 10,000/day.
So `python -m retire fetch-climate` is resumable: it fills data/derived/climate.json a town
at a time, paced under those limits, stops at its budget and picks up where it left off on
the next run. The collect workflow runs it nightly until every town is done.

Indicators (per year, averaged over the two years):
  hot_days          days with max temperature >= 38 C
  heat_stress_days  days with "feels like" max >= 40 C (catches humid heat on the coast)
  cold_nights       nights with min temperature <= 8 C
  rain_mm           annual rainfall (shown, not scored)
"""
from __future__ import annotations

import json
import time
from datetime import date

import pandas as pd
import requests

from . import config

START, END = "2024-01-01", "2025-12-31"
YEARS = 2
DAILY = "temperature_2m_max,temperature_2m_min,apparent_temperature_max,precipitation_sum"
DERIVED = config.DATA / "derived" / "climate.json"
WEIGHT = 53            # Open-Meteo call weight of one town (731 days / 14, 4 variables)
PAUSE_S = 40           # 90 towns/hour * 53 = 4,770 < 5,000/hour
MAX_TOWNS_PER_RUN = 180  # 180 * 53 = 9,540 < 10,000/day


def load() -> dict:
    return json.loads(DERIVED.read_text()) if DERIVED.exists() else {"period": f"{START} to {END}", "towns": {}}


def save(d: dict) -> None:
    DERIVED.parent.mkdir(parents=True, exist_ok=True)
    d["as_of"] = date.today().isoformat()
    DERIVED.write_text(json.dumps(d, indent=0))


def summarise_daily(daily: dict) -> dict:
    d = pd.DataFrame(daily)
    d["time"] = pd.to_datetime(d["time"])
    m = d.groupby(d.time.dt.month)
    r1 = lambda v: None if pd.isna(v) else round(float(v), 1)
    return {
        "hot_days": round(float((d.temperature_2m_max >= 38).sum()) / YEARS),
        "heat_stress_days": round(float((d.apparent_temperature_max >= 40).sum()) / YEARS),
        "cold_nights": round(float((d.temperature_2m_min <= 8).sum()) / YEARS),
        "rain_mm": round(float(d.precipitation_sum.sum()) / YEARS),
        "tmax_monthly": [r1(v) for v in m.temperature_2m_max.mean().reindex(range(1, 13))],
        "tmin_monthly": [r1(v) for v in m.temperature_2m_min.mean().reindex(range(1, 13))],
    }


def fetch_all(towns: pd.DataFrame, max_towns: int = MAX_TOWNS_PER_RUN, max_minutes: float = 115) -> int:
    """Fetch towns not yet in climate.json. Returns how many are still missing."""
    d = load()
    todo = [t for t in towns.itertuples() if t.id not in d["towns"]]
    print(f"climate: {len(d['towns'])} done, {len(todo)} to fetch")
    s, t0, done = requests.Session(), time.time(), 0
    for t in todo[:max_towns]:
        if (time.time() - t0) / 60 > max_minutes:
            break
        params = {"latitude": t.lat, "longitude": t.lon, "start_date": START, "end_date": END,
                  "daily": DAILY, "timezone": "Asia/Kolkata"}
        try:
            r = s.get(config.OPEN_METEO_ARCHIVE, params=params, timeout=90)
            if r.status_code == 429:
                print("climate: Open-Meteo rate limit reached; stopping, will resume next run")
                break
            r.raise_for_status()
            d["towns"][t.id] = summarise_daily(r.json()["daily"])
            done += 1
            if done % 10 == 0:
                save(d)
        except Exception as e:
            print(f"climate: {t.id} failed: {e}")
        time.sleep(PAUSE_S)
    save(d)
    missing = len(todo) - done
    print(f"climate: fetched {done} this run, {missing} still missing")
    return missing


def indicators(towns: pd.DataFrame) -> pd.DataFrame:
    if not DERIVED.exists():
        return pd.DataFrame()
    d = load()
    ids = set(towns.id)
    rows = [{"id": tid, **v, "climate_period": d.get("period")} for tid, v in d["towns"].items() if tid in ids]
    return pd.DataFrame(rows).set_index("id") if rows else pd.DataFrame()
