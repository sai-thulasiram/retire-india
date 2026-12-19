import pandas as pd
import pytest

from retire import config, safety


def setup(tmp_path, monkeypatch, crimes, units, links):
    monkeypatch.setattr(config, "MANUAL", tmp_path)
    zero = {f"{m}_{y}": 0 for m in safety.HEADS for y in safety.YEARS}
    pd.DataFrame([{**zero, **c} for c in crimes]).to_csv(tmp_path / "ncrb_district_crime.csv", index=False)
    pd.DataFrame(units, columns=["lgd_dist", "unit", "unit_name", "pop_2011", "method"]
                 ).to_csv(tmp_path / "district_units.csv", index=False)
    pd.DataFrame([{"cpcb_name": n, "lgd_dist": d} for n, d in links]).to_csv(tmp_path / "town_district.csv", index=False)
    return safety.indicators(pd.DataFrame({"id": [n.lower() for n, _ in links], "cpcb_name": [n for n, _ in links]}))


def test_rates_split_districts_and_gaps(tmp_path, monkeypatch):
    out = setup(tmp_path, monkeypatch,
        [{"lgd_dist": 1, "murder_2023": 4, "murder_2024": 2, "theft_2023": 100, "theft_2024": 300},
         {"lgd_dist": 2, "murder_2023": 10, "murder_2024": 6},            # parent, shrunk in 2024
         {"lgd_dist": 3, "murder_2023": None, "murder_2024": 4},          # child: its 2023 cases are in the parent
         {"lgd_dist": 4, "murder_2023": 9}],
        [(1, 1, "A", 200_000, "own"), (2, 2, "B + C", 500_000, "regrouped"), (3, 2, "B + C", 500_000, "regrouped"),
         (4, 4, "D", None, "own")],
        [("TownA", 1), ("TownB", 2), ("TownC", 3), ("TownD", 4)])
    assert out.loc["towna", "violent_rate"] == 1.5 and out.loc["towna", "property_rate"] == 100.0
    assert pd.isna(out.loc["towna", "safety_note"])
    assert out.loc["townb", "violent_rate"] == out.loc["townc", "violent_rate"] == 2.0   # (10 + 6+4)/2 per 5 lakh
    assert "Split since" in out.loc["townc", "safety_note"] and out.loc["townc", "district"] == "B + C"
    assert pd.isna(out.loc["townd", "violent_rate"]) and "no rate" in out.loc["townd", "safety_note"]


def test_units_link_new_districts_to_parents_but_not_old_neighbours():
    d = pd.DataFrame([(1, "P", "S", 10), (2, "Q", "S", 20), (3, "New", "S", None), (4, "Solo", "S", 30),
                      (5, "R1", "AP", 40), (6, "R2", "AP", None), (7, "X", "Delhi", 50), (8, "Y", "Delhi", None),
                      (9, "Lost", "S", None)], columns=["lgd_dist", "district", "state", "census2011"])
    links = [(3, 10, 0.95), (3, 20, 0.05), (1, 20, 0.3), (6, 40, 1.0)]   # 5% sliver and old-old overlap are ignored
    u = safety.build_units(d, links, {10: 100, 20: 200, 30: 300, 40: 400}, {5: 250, 6: 150}).set_index("lgd_dist")
    assert u.unit[1] == u.unit[3] and u.unit_name[1] == "New + P" and u.pop_2011[3] == 100
    assert u.method[2] == u.method[4] == "own" and u.pop_2011[2] == 200
    assert u.pop_2011[5] == 250 and u.method[6] == "recount"
    assert u.unit[7] == u.unit[8] and u.pop_2011[8] == safety.DELHI_POP_2011
    assert pd.isna(u.pop_2011[9])


def test_committed_units_conserve_the_census():
    u = pd.read_csv(config.MANUAL / "district_units.csv")
    assert u.lgd_dist.is_unique
    assert u.groupby("unit")[["pop_2011", "method"]].nunique(dropna=False).max().max() == 1
    assert u.drop_duplicates("unit").pop_2011.sum() == pytest.approx(1_210_854_977, rel=0.001)
