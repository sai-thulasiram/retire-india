"""Air pillar indicators from CPCB daily city-average AQI bulletins."""
from __future__ import annotations

import pandas as pd

from . import config


def load_bulletins(path=None) -> pd.DataFrame:
    df = pd.read_csv(path or config.AQI_BULLETINS_FILE, low_memory=False)
    df = df.rename(columns=str.lower)
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    df["aqi"] = pd.to_numeric(df["aqi"], errors="coerce")
    df = df.dropna(subset=["date", "aqi", "city"])
    df = df[(df.aqi >= 0) & (df.aqi <= 500)]          # CPCB AQI scale is 0-500
    df = df.drop_duplicates(["date", "city"])
    if config.EXCLUDED_MONITORS_FILE.exists():
        df = df[~df.city.isin(set(pd.read_csv(config.EXCLUDED_MONITORS_FILE).cpcb_name))]
    if config.MONITOR_MERGES_FILE.exists():           # e.g. two Loni monitors -> one town (daily mean)
        m = pd.read_csv(config.MONITOR_MERGES_FILE)
        df["city"] = df.city.replace(dict(zip(m.cpcb_name, m.merge_into)))
        df = df.groupby(["date", "city"], as_index=False).aqi.mean()
    return df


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
            "air_stale": bool((newest - last).days > config.AIR_STALE_DAYS),
        }
    out = pd.DataFrame.from_dict(rows, orient="index")
    meta = {
        "window_start": (newest - pd.Timedelta(days=config.AIR_WINDOW_DAYS - 1)).date().isoformat(),
        "window_end": newest.date().isoformat(),
        "profile_years": config.AIR_PROFILE_YEARS,
        "min_days": config.AIR_MIN_DAYS,
    }
    return out, meta
