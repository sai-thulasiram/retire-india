import json

import pandas as pd

from retire import airports, config, healthcare


def test_airport_nearest_and_major(tmp_path, monkeypatch):
    f = tmp_path / "airports_in.csv"
    pd.DataFrame([
        {"ident": "A", "iata_code": "MYQ", "name": "Mysore", "type": "medium_airport", "municipality": "", "lat": 12.23, "lon": 76.66},
        {"ident": "B", "iata_code": "BLR", "name": "Bengaluru", "type": "large_airport", "municipality": "", "lat": 13.20, "lon": 77.71},
    ]).to_csv(f, index=False)
    monkeypatch.setattr(airports, "FILE", f)
    out = airports.indicators(pd.DataFrame({"id": ["mysuru"], "lat": [12.30], "lon": [76.64]}))
    r = out.loc["mysuru"]
    assert r.airport_iata == "MYQ" and r.airport_km < 15
    assert r.major_airport_iata == "BLR" and 130 < r.major_airport_km < 175


def test_india_hospitals_dedupe_and_per_town_counts():
    import numpy as np
    elements = [
        {"type": "node", "id": 1, "lat": 12.31, "lon": 76.64, "tags": {"name": "Near", "emergency": "yes"}},
        {"type": "way", "id": 2, "center": {"lat": 12.50, "lon": 76.64}, "tags": {"name": "Far"}},
        {"type": "node", "id": 1, "lat": 12.31, "lon": 76.64, "tags": {"name": "Near"}},   # same hospital from 2nd tag query
        {"type": "node", "id": 3, "lat": 12.30, "lon": 76.65, "tags": {}},               # unnamed
        {"type": "node", "id": 4, "lat": 28.60, "lon": 77.20, "tags": {"name": "Delhi"}}, # far away
        {"type": "relation", "id": 5, "tags": {"name": "no coordinates"}},
    ]
    hosp = healthcare.hospitals_from(elements)
    assert len(hosp) == 4
    H = np.radians(np.array([[h["lat"], h["lon"]] for h in hosp]))
    p = healthcare.per_town(12.30, 76.64, hosp, H)
    assert p["hospitals_30km"] == 3 and p["hospitals_15km"] == 2
    assert p["emergency_15km"] == 1 and p["hospital_nearest_km"] < 2
    assert [h["name"] for h in p["nearby"]] == ["Near", "Far"]


def test_climate_summary_from_daily():
    from retire import climate
    days = pd.date_range("2024-01-01", "2025-12-31")
    hot = days.month.isin([4, 5])                    # Apr-May hot
    daily = {
        "time": days.strftime("%Y-%m-%d").tolist(),
        "temperature_2m_max": [40.0 if h else 30.0 for h in hot],
        "temperature_2m_min": [6.0 if m == 1 else 20.0 for m in days.month],
        "apparent_temperature_max": [42.0 if m == 5 else 30.0 for m in days.month],
        "precipitation_sum": [1.0] * len(days),
    }
    c = climate.summarise_daily(daily)
    assert c["hot_days"] == 61 and c["heat_stress_days"] == 31 and c["cold_nights"] == 31
    assert c["rain_mm"] == 366 and c["tmax_monthly"][4] == 40.0 and len(c["tmin_monthly"]) == 12


def test_healthcare_reads_committed_summary(tmp_path, monkeypatch):
    f = tmp_path / "healthcare.json"
    f.write_text(json.dumps({"as_of": "2026-12-06", "towns": {"mysuru": {"hospitals_15km": 40, "hospitals_30km": 55,
                 "hospital_nearest_km": 0.8, "emergency_15km": 3, "nearby": []}}}))
    monkeypatch.setattr(healthcare, "DERIVED", f)
    out = healthcare.indicators(pd.DataFrame({"id": ["mysuru", "other"]}))
    assert list(out.index) == ["mysuru"] and out.loc["mysuru", "health_as_of"] == "2026-12-06"


def test_tiles_cover_india_without_gaps():
    t = healthcare.tiles()
    assert t[0][:2] == (6.0, 68.0) and max(x[2] for x in t) == 37.5 and max(x[3] for x in t) == 98.5
    area = sum((n - s) * (e - w) for s, w, n, e in t)
    assert abs(area - (37.5 - 6.0) * (98.5 - 68.0)) < 1e-9


def test_hospitals_from_osmium_export():
    lines = [
        '{"type":"Feature","geometry":{"type":"Point","coordinates":[76.64,12.30]},"properties":{"amenity":"hospital","name":"A"}}',
        '\x1e{"type":"Feature","geometry":{"type":"Polygon","coordinates":[[[76.0,12.0],[76.2,12.0],[76.2,12.2],[76.0,12.2]]]},"properties":{"healthcare":"hospital","emergency":"yes"}}',
        "",
    ]
    h = healthcare.hospitals_from_geojsonseq(lines)
    assert h[0] == {"lat": 12.3, "lon": 76.64, "name": "A", "emergency": None}
    assert (h[1]["lat"], h[1]["lon"], h[1]["emergency"]) == (12.1, 76.1, "yes")
