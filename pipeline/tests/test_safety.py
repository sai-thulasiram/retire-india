import pandas as pd

from retire import config, safety


def test_rates_and_post2011_gap(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "MANUAL", tmp_path)
    cols = {f"{m}_{y}": 0 for m in safety.HEADS for y in safety.YEARS}
    a = {**cols, "lgd_dist": 1, "district": "A", "state": "S", "pop_total": 200_000, "pop_status": "ok",
         "murder_2023": 4, "murder_2024": 2, "theft_2023": 100, "theft_2024": 300}
    b = {**cols, "lgd_dist": 2, "district": "B", "state": "S", "pop_total": None, "pop_status": "post2011", "murder_2023": 9}
    pd.DataFrame([a, b]).to_csv(tmp_path / "ncrb_district_crime.csv", index=False)
    pd.DataFrame([{"cpcb_name": "TownA", "lgd_dist": 1, "district": "A", "district_state": "S"},
                  {"cpcb_name": "TownB", "lgd_dist": 2, "district": "B", "district_state": "S"}]
                 ).to_csv(tmp_path / "town_district.csv", index=False)
    towns = pd.DataFrame({"id": ["a", "b"], "cpcb_name": ["TownA", "TownB"]})
    out = safety.indicators(towns)
    assert out.loc["a", "violent_rate"] == 1.5      # (4+2)/2 per year / 2 lakh
    assert out.loc["a", "property_rate"] == 100.0   # (100+300)/2 / 2 lakh
    assert pd.isna(out.loc["b", "violent_rate"]) and "after Census 2011" in out.loc["b", "safety_note"]
