import pandas as pd
import pytest

from retire import air, score, towns


def test_pct_lower_is_better():
    s = pd.Series([50, 100, 200])
    p = score.pct(s, -1)
    assert p.iloc[0] == 100 and p.iloc[2] < p.iloc[1] < p.iloc[0]


def test_pct_higher_is_better():
    p = score.pct(pd.Series([1, 5, 9]), +1)
    assert p.iloc[2] == 100 and p.iloc[0] < p.iloc[1]


def test_overall_ignores_missing_pillars():
    df = pd.DataFrame({"air": [80, 40], "crowding": [60, None], "climate": [None, None],
                       "healthcare": [None, None], "cost": [None, None]})
    o = score.overall(df)
    assert o.iloc[0] == 70 and o.iloc[1] == 40


def test_norm_and_slug():
    assert towns.norm("Mysūru") == "mysuru"
    assert towns.slug("Aurangabad (Bihar)") == "aurangabad-bihar"
    assert towns.split_hint("Aurangabad (Bihar)") == ("Aurangabad", "Bihar")


def test_pick_needs_a_dominant_candidate():
    a = {"geonameid": 1, "population": 1_000_000}
    b = {"geonameid": 2, "population": 900_000}
    c = {"geonameid": 3, "population": 100_000}
    assert towns.pick([a, b]) is None
    assert towns.pick([a, c]) is a


def test_air_indicators_window_and_coverage():
    days = pd.date_range("2025-01-01", "2025-12-31")
    clean = pd.DataFrame({"date": days, "city": "Clean", "aqi": 50})
    dirty = pd.DataFrame({"date": days, "city": "Dirty", "aqi": 250})
    sparse = pd.DataFrame({"date": days[:30], "city": "Sparse", "aqi": 80})
    out, meta = air.indicators(pd.concat([clean, dirty, sparse]))
    assert set(out.index) == {"Clean", "Dirty"}          # Sparse dropped: < 200 days
    assert out.loc["Dirty", "bad_days"] == 365
    assert out.loc["Clean", "bad_days"] == 0
    assert meta["window_end"] == "2025-12-31"


@pytest.mark.slow
def test_full_build_on_real_data():
    from retire import build, config
    if not config.AQI_BULLETINS_FILE.exists():
        pytest.skip("run `python -m retire fetch-air` first")
    p = build.run(publish=False)
    assert p["meta"]["town_count"] > 150
    ids = [t["id"] for t in p["towns"]]
    assert len(ids) == len(set(ids))
