"""Air pillar indicators from CPCB daily city-average AQI bulletins.

The bulletin archive is updated by hand, sometimes many months apart. Days after it ends are
filled from CPCB's 4 pm station AQI, averaged by city, which is how the bulletin itself is made.
"""
from __future__ import annotations

import pandas as pd

from . import config


def station_city_daily(path, since) -> pd.DataFrame:
    """Daily city AQI from the station file: mean of the 4 pm station values, under bulletin names."""
    s = pd.read_parquet(path, columns=["City", "Station Name", "Date", "16:00:00"])
    s.columns = ["city", "station", "date", "aqi"]
    s["date"] = pd.to_datetime(s.date, errors="coerce")
    s["aqi"] = pd.to_numeric(s.aqi, errors="coerce")
    s = s[(s.date > since) & s.aqi.between(0, 500)].dropna(subset=["city"])
    source_city = s.city.astype(str).str.strip()
    s["city"] = source_city
    for r in pd.read_csv(config.STATION_NAMES_FILE, keep_default_na=False).itertuples():
        hit = source_city.eq(r.station_city) & s.station.astype(str).str.contains(r.station_contains, regex=False)
        s.loc[hit, "city"] = r.cpcb_name
    return s.groupby(["date", "city"], as_index=False).aqi.mean().round({"aqi": 0})


def extend(df: pd.DataFrame, daily: pd.DataFrame) -> pd.DataFrame:
    """Append station-derived days after the archive ends, town by town, and only for towns whose
    station values reproduce their own bulletins over the archive's last 12 months. This keeps out
    namesakes, regrouped monitors and towns the archive does not know."""
    end = df.date.max()
    recent = df[df.date > end - pd.Timedelta(days=config.AIR_WINDOW_DAYS)]
    both = recent.merge(daily, on=["date", "city"], suffixes=("", "_station"))
    agrees = (both.aqi - both.aqi_station).abs() <= config.AIR_MATCH_TOLERANCE
    g = agrees.groupby(both.city).agg(["mean", "size"])
    ok = set(g.index[(g["mean"] >= config.AIR_MATCH_SHARE) & (g["size"] >= config.AIR_MATCH_MIN_DAYS)])
    new = daily[(daily.date > end) & daily.city.isin(ok)]
    skipped = sorted(set(daily[daily.date > end].city) - ok)
    print(f"air: {len(new)} station-derived days for {new.city.nunique()} towns after {end.date()}; "
          f"not extended (no or poor match): {', '.join(skipped) or 'none'}")
    return pd.concat([df.assign(from_stations=False), new.assign(from_stations=True)], ignore_index=True)


def load_bulletins(path=None) -> pd.DataFrame:
    df = pd.read_csv(path or config.AQI_BULLETINS_FILE, low_memory=False)
    df = df.rename(columns=str.lower)
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    df["aqi"] = pd.to_numeric(df["aqi"], errors="coerce")
    df = df.dropna(subset=["date", "aqi", "city"])
    df = df[(df.aqi >= 0) & (df.aqi <= 500)]          # CPCB AQI scale is 0-500
    df = df.drop_duplicates(["date", "city"])
    df = df.assign(pollutant=df.get("prominent_pollutant"))[["date", "city", "aqi", "pollutant"]]
    if config.AQI_STATIONS_FILE.exists():
        since = df.date.max() - pd.Timedelta(days=config.AIR_WINDOW_DAYS)
        df = extend(df, station_city_daily(config.AQI_STATIONS_FILE, since))
    else:
        df["from_stations"] = False
    if config.EXCLUDED_MONITORS_FILE.exists():
        df = df[~df.city.isin(set(pd.read_csv(config.EXCLUDED_MONITORS_FILE).cpcb_name))]
    if config.MONITOR_MERGES_FILE.exists():           # e.g. two Loni monitors -> one town (daily mean)
        m = pd.read_csv(config.MONITOR_MERGES_FILE)
        df["city"] = df.city.replace(dict(zip(m.cpcb_name, m.merge_into)))
        df = df.groupby(["date", "city"], as_index=False).agg(aqi=("aqi", "mean"), from_stations=("from_stations", "max"),
                                                              pollutant=("pollutant", lambda p: ", ".join(p.dropna().astype(str)) or None))
    return df


DRIVERS = {"pm10": "PM10", "pm25": "PM2.5", "o3": "O3"}


def drivers(prof: pd.DataFrame) -> dict:
    """On days at "Moderate" or worse, which pollutant CPCB names as the main one. Bulletin days only:
    the station file has no pollutant. A day can name two, so the shares can add up to more than 1."""
    if "pollutant" not in prof:
        return {"drivers_days": 0}
    bad = prof[(prof.aqi > config.AIR_SENSITIVE_THRESHOLD) & prof.pollutant.notna()]
    out = {"drivers_days": int(len(bad))}
    if len(bad) < config.AIR_DRIVER_MIN_DAYS:
        return out
    p = bad.pollutant.astype(str)
    for key, name in DRIVERS.items():
        out[f"drivers_{key}"] = round(float(p.str.contains(name, regex=False).mean()), 2)
    by_month = bad.date.dt.month.value_counts(normalize=True)
    out["drivers_months"] = sorted(int(m) for m, s in by_month.nlargest(3).items() if s >= 0.12)
    return out


def indicators(df: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Per town: the most recent 12-month window holding at least 6 months (180 days) of readings.
    Normally that is the newest 12 months in the data. For a monitor that reports patchily or has
    stopped, we step back a month at a time to its latest well-covered year and flag it as older.
    Windows ending more than AIR_MAX_AGE_YEARS before the newest bulletin are not used."""
    newest = df.date.max()
    oldest_ok = newest - pd.DateOffset(years=config.AIR_MAX_AGE_YEARS)
    span = pd.Timedelta(days=config.AIR_WINDOW_DAYS)
    rows = {}
    for city, g in df.groupby("city"):
        dates = g.date.sort_values()
        last, win = dates.iloc[-1], None
        while last >= oldest_ok:
            n = int(((dates > last - span) & (dates <= last)).sum())
            if n >= config.AIR_MIN_DAYS:
                win = g[(g.date > last - span) & (g.date <= last)]
                break
            prev = dates[dates <= last - pd.Timedelta(days=30)]
            if prev.empty:
                break
            last = prev.iloc[-1]
        if win is None:
            continue
        prof = g[g.date > last - pd.DateOffset(years=config.AIR_PROFILE_YEARS)]
        monthly = prof.groupby(prof.date.dt.month).aqi.mean().round(0).reindex(range(1, 13))
        rows[city] = {
            "coverage_days": len(win),
            "mean_aqi": round(float(win.aqi.mean()), 0),
            # scale "poor or worse" days to a full year when readings are partial
            "bad_days": round(float((win.aqi > config.AIR_BAD_THRESHOLD).sum()) * config.AIR_WINDOW_DAYS / len(win), 0),
            "worst_month": int(monthly.idxmax()) if monthly.notna().any() else None,
            "worst_month_aqi": float(monthly.max()) if monthly.notna().any() else None,
            "monthly": [None if pd.isna(v) else int(v) for v in monthly],
            "air_window_start": (last - pd.Timedelta(days=config.AIR_WINDOW_DAYS - 1)).date().isoformat(),
            "air_window_end": last.date().isoformat(),
            **drivers(prof),
            "air_station_days": int(win.from_stations.sum()) if "from_stations" in win else 0,
            "air_stale": bool((newest - last).days > config.AIR_STALE_DAYS),
        }
    out = pd.DataFrame.from_dict(rows, orient="index")
    meta = {
        "window_start": (newest - pd.Timedelta(days=config.AIR_WINDOW_DAYS - 1)).date().isoformat(),
        "window_end": newest.date().isoformat(),
        "archive_end": (df[~df.from_stations.astype(bool)] if "from_stations" in df else df).date.max().date().isoformat(),
        "profile_years": config.AIR_PROFILE_YEARS,
        "min_days": config.AIR_MIN_DAYS,
    }
    return out, meta
