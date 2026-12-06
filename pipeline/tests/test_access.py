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


def test_overpass_parse_dedupes_and_counts():
    text = json.dumps({"elements": [
        {"type": "node", "id": 1, "lat": 12.31, "lon": 76.64, "tags": {"name": "Near", "emergency": "yes"}},
        {"type": "way", "id": 2, "center": {"lat": 12.50, "lon": 76.64}, "tags": {"name": "Far"}},
        {"type": "node", "id": 1, "lat": 12.31, "lon": 76.64, "tags": {"name": "Near"}},   # duplicate from 2nd tag query
        {"type": "node", "id": 3, "lat": 12.30, "lon": 76.65, "tags": {}},               # unnamed
    ]})
    p = healthcare.parse(text, 12.30, 76.64)
    assert p["hospitals_30km"] == 3 and p["hospitals_15km"] == 2
    assert p["emergency_15km"] == 1 and p["hospital_nearest_km"] < 2
    assert [h["name"] for h in p["nearby"]] == ["Near", "Far"]


def test_healthcare_reads_committed_summary(tmp_path, monkeypatch):
    f = tmp_path / "healthcare.json"
    f.write_text(json.dumps({"as_of": "2026-12-06", "towns": {"mysuru": {"hospitals_15km": 40, "hospitals_30km": 55,
                 "hospital_nearest_km": 0.8, "emergency_15km": 3, "nearby": []}}}))
    monkeypatch.setattr(healthcare, "DERIVED", f)
    out = healthcare.indicators(pd.DataFrame({"id": ["mysuru", "other"]}))
    assert list(out.index) == ["mysuru"] and out.loc["mysuru", "health_as_of"] == "2026-12-06"
