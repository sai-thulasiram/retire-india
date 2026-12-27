import re

import pandas as pd
import pytest

from retire import air, build, config, pages


def stations(tmp_path, rows):
    f = tmp_path / "stations.parquet"
    pd.DataFrame(rows, columns=["City", "Station Name", "Date", "16:00:00"]).to_parquet(f)
    return f


def test_station_readings_average_by_city_and_split_the_two_aurangabads(tmp_path):
    d = pd.Timestamp("2026-11-01")
    f = stations(tmp_path, [
        ("Mysuru", "A - KSPCB", d, 40.0), ("Mysuru", "B - KSPCB", d, 61.0),
        ("Mysuru", "C - KSPCB", d, None),                       # silent station: ignored, not zero
        ("Aurangabad", "Gurdeo Nagar - BSPCB", d, 180.0), ("Aurangabad", "Waluj - MPCB", d, 80.0),
        ("Leh ", "Leh - LPCC", d, 30.0), ("Old", "Old - X", pd.Timestamp("2020-01-01"), 30.0)])
    out = air.station_city_daily(f, pd.Timestamp("2026-01-01")).set_index("city").aqi.to_dict()
    assert out == {"Mysuru": 50, "Aurangabad (Bihar)": 180, "Aurangabad (Maharashtra)": 80, "Leh": 30}


def test_only_towns_that_reproduce_their_bulletins_are_extended():
    days, later = pd.date_range("2026-07-01", periods=60), pd.date_range("2026-08-30", periods=5)
    frame = lambda city, dates, v: pd.DataFrame({"date": dates, "city": city, "aqi": float(v)})
    archive = pd.concat([frame("Good", days, 100), frame("Namesake", days, 100), frame("Short", days[-10:], 100)])
    daily = pd.concat([frame(c, days.append(later), v) for c, v in
                       [("Good", 101), ("Namesake", 160), ("Short", 100), ("Unknown", 50)]])
    out = air.extend(archive, daily)
    new = out[out.from_stations]
    assert set(new.city) == {"Good"} and len(new) == 5
    assert (out[(out.city == "Good") & ~out.from_stations].aqi == 100).all()   # bulletins are never overwritten


def test_station_days_and_archive_end_are_reported():
    days = pd.date_range("2026-01-01", periods=250)
    df = pd.DataFrame({"date": days, "city": "T", "aqi": 80.0, "from_stations": [False] * 240 + [True] * 10})
    out, meta = air.indicators(df)
    assert out.loc["T", "air_station_days"] == 10
    assert meta["archive_end"] == days[239].date().isoformat() and meta["window_end"] == days[-1].date().isoformat()


def payload(generated="2026-12-01", aqi=50):
    return {"meta": {"generated": generated, "air": {"window_end": "2026-11-30"}}, "towns": [{"id": "a", "aqi": aqi}]}


def test_generated_date_moves_only_when_data_changes():
    old = payload()
    assert build.keep_date_if_unchanged(payload("2026-12-19"), old)["meta"]["generated"] == "2026-12-01"
    assert build.keep_date_if_unchanged(payload("2026-12-19", aqi=51), old)["meta"]["generated"] == "2026-12-19"
    assert build.keep_date_if_unchanged(payload("2026-12-19"), None)["meta"]["generated"] == "2026-12-19"


def test_validate_blocks_air_data_going_backwards():
    n = 60
    df = pd.DataFrame({"lat": 20.0, "lon": 77.0, "mean_aqi": 80.0, "score_air": 70.0,
                       "air_window_end": "2026-10-25"}, index=[f"t{i}" for i in range(n)])
    prev = {"meta": {"air": {"window_end": "2026-11-30"}}, "towns": []}
    assert any("backwards" in p for p in build.validate(df, prev))
    assert build.validate(df.assign(air_window_end="2026-11-30"), prev) == []


def test_failed_validation_fails_the_graph_run(monkeypatch):
    from retire import graph

    class Fake:
        def invoke(self, *_):
            return {"problems": ["AQI outside 0-500"]}
    monkeypatch.setattr(graph, "make_graph", lambda ask: Fake())
    with pytest.raises(SystemExit):
        graph.run()


def test_every_page_sends_a_page_view_even_without_a_compare_button():
    html = pages.shell("t", "d", "/state/x/", "<h1>x</h1>")
    assert html.index("'page_view'") < html.index("if(!b) return")
    assert len(re.findall("'page_view'", html)) == 1


def test_breathing_drivers_count_only_named_days_above_100():
    from retire import air
    d = pd.date_range("2024-01-01", periods=40)
    prof = pd.DataFrame({"date": d, "aqi": [150.0] * 30 + [60.0] * 10,
                         "pollutant": ["PM10"] * 20 + ["PM10, PM2.5"] * 5 + [None] * 5 + ["O3"] * 10})
    out = air.drivers(prof)
    assert out["drivers_days"] == 25 and out["drivers_pm10"] == 1.0 and out["drivers_pm25"] == 0.2
    assert out["drivers_o3"] == 0.0 and out["drivers_months"] == [1]
    few = air.drivers(prof.head(10))
    assert few == {"drivers_days": 10}
