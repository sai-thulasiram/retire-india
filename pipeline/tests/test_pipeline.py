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


def test_missing_data_is_never_ranked(monkeypatch):
    monkeypatch.setattr(score.config, "LIVE_PILLAR_SHARE", 0.5)  # 3-town example: 2 of 3 counts as live
    # The reviewer's case: town A has only a great air score, town B has everything.
    df = pd.DataFrame({"air": [90, 85, 70], "safety": [None, 75, 60], "airport": [None, 70, 50],
                       "crowding": [None, 80, 40], "healthcare": [None, None, None]})
    o = score.overall(df)
    assert pd.isna(o.iloc[0])                       # A is not ranked, not 90
    assert o.iloc[1] == 78 and o.iloc[2] == 55      # complete towns: mean of the 4 live pillars
    assert list(score.coverage(df).round(2)) == [0.25, 1.0, 1.0]
    assert score.live_pillars(df) == ["air", "safety", "airport", "crowding"]  # healthcare not live yet


def test_benchmarks_are_fixed_not_relative():
    s = pd.Series([30.0, 115.0, 200.0, 400.0])
    assert list(score.bench(s, 30, 200)) == [100, 50, 0, 0]
    # adding towns does not change an existing town's benchmark score
    assert score.bench(pd.Series([115.0]), 30, 200).iloc[0] == 50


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


def test_half_collected_pillar_does_not_unrank_towns():
    # Climate arrives over two nights; at 60% coverage it must not push 40% of towns out of the ranking.
    df = pd.DataFrame({"air": [80, 70, 60, 50, 40], "climate": [90, 90, 90, None, None]})
    assert score.live_pillars(df) == ["air"]
    assert score.overall(df).notna().all()
