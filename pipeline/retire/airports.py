"""Airport access: straight-line distance to the nearest airport with scheduled flights.

Source: OurAirports (public domain). data/manual/airports_in.csv keeps Indian airports
that have scheduled service and an IATA code; `python -m retire fetch-airports` refreshes it.
Straight-line distance understates road distance in hills and across rivers; the site says so.
"""
from __future__ import annotations

import io

import pandas as pd
import requests

from . import config
from .healthcare import haversine_km

URL = "https://raw.githubusercontent.com/davidmegginson/ourairports-data/main/airports.csv"
FILE = config.MANUAL / "airports_in.csv"
TYPES = ["large_airport", "medium_airport", "small_airport"]


def fetch() -> None:
    a = pd.read_csv(io.BytesIO(requests.get(URL, timeout=120).content), low_memory=False)
    a = a[(a.iso_country == "IN") & (a.scheduled_service == "yes") & a.type.isin(TYPES) & a.iata_code.notna()]
    out = a[["ident", "iata_code", "name", "type", "municipality", "latitude_deg", "longitude_deg"]]
    out.rename(columns={"latitude_deg": "lat", "longitude_deg": "lon"}).to_csv(FILE, index=False)
    print(f"airports: {len(out)} with scheduled service")


def indicators(towns: pd.DataFrame) -> pd.DataFrame:
    if not FILE.exists():
        return pd.DataFrame()
    ap = pd.read_csv(FILE)
    rows = []
    for t in towns.itertuples():
        d = sorted(((haversine_km(t.lat, t.lon, a.lat, a.lon), a) for a in ap.itertuples()), key=lambda x: x[0])
        near_km, near = d[0]
        big_km, big = next((x for x in d if x[1].type == "large_airport"), (None, None))
        rows.append({
            "id": t.id,
            "airport_km": round(near_km, 0),
            "airport_name": near.name, "airport_iata": near.iata_code,
            "major_airport_km": round(big_km, 0) if big_km is not None else None,
            "major_airport_name": big.name if big is not None else None,
            "major_airport_iata": big.iata_code if big is not None else None,
        })
    return pd.DataFrame(rows).set_index("id")
