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
    return df.drop_duplicates(["date", "city"])


def indicators(df: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    end = df.date.max()
    start = end - pd.Timedelta(days=config.AIR_WINDOW_DAYS - 1)
    win = df[df.date >= start]

    g = win.groupby("city")
    out = pd.DataFrame({
        "coverage_days": g.aqi.size(),
        "mean_aqi": g.aqi.mean().round(0),
        "bad_days": g.aqi.apply(lambda s: int((s > config.AIR_BAD_THRESHOLD).sum())),
    })
    # scale bad days to a full year when coverage is partial
    out["bad_days"] = (out.bad_days * config.AIR_WINDOW_DAYS / out.coverage_days).round(0)

    prof_start = end - pd.DateOffset(years=config.AIR_PROFILE_YEARS) + pd.Timedelta(days=1)
    prof = df[df.date >= prof_start].assign(month=lambda d: d.date.dt.month)
    monthly = prof.groupby(["city", "month"]).aqi.mean().round(0).unstack()
    monthly = monthly.reindex(columns=range(1, 13))
    out["worst_month"] = monthly.idxmax(axis=1)
    out["worst_month_aqi"] = monthly.max(axis=1)
    out["monthly"] = monthly.apply(lambda r: [None if pd.isna(v) else int(v) for v in r], axis=1)

    out = out[out.coverage_days >= config.AIR_MIN_DAYS]
    meta = {
        "window_start": start.date().isoformat(),
        "window_end": end.date().isoformat(),
        "profile_years": config.AIR_PROFILE_YEARS,
        "min_days": config.AIR_MIN_DAYS,
    }
    return out, meta
