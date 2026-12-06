"""Deterministic scoring. No LLM is involved: same inputs -> same scores.

Each indicator becomes a 0-100 score:
  - against a fixed benchmark (best -> 100, worst -> 0) where a recognised scale exists,
    so a town's score does not move when other towns are added;
  - as a percentile among towns only where no standard exists (district crime rates).
A pillar is the weighted mean of its indicators. Missing data is never scored as good or bad:
see coverage() and the ranking rule in the site, which ranks only towns with every live pillar.
"""
from __future__ import annotations

import pandas as pd

from . import config


def pct(series: pd.Series, direction: int) -> pd.Series:
    """0-100 percentile among towns that have a value; 100 = best."""
    r = series.rank(pct=True, method="average")
    if direction < 0:
        r = 1 - r + (1 / series.notna().sum())
    return (r.clip(0, 1) * 100).round(0)


def bench(series: pd.Series, best: float, worst: float) -> pd.Series:
    """Linear 100 at `best`, 0 at `worst`, clipped. Works for either direction."""
    return ((series - worst) / (best - worst) * 100).clip(0, 100).round(0)


def indicator_score(series: pd.Series, direction: int, benchmark) -> pd.Series:
    return pct(series, direction) if benchmark is None else bench(series, *benchmark)


def pillar_scores(df: pd.DataFrame) -> pd.DataFrame:
    out = pd.DataFrame(index=df.index)
    for pillar, inds in config.INDICATORS.items():
        parts, weights = [], []
        for col, direction, w, benchmark in inds:
            if col in df and df[col].notna().any():
                parts.append(indicator_score(df[col].astype(float), direction, benchmark) * w)
                weights.append(df[col].notna() * w)
        if not parts:
            out[pillar] = pd.NA
            continue
        num = sum(p.fillna(0) for p in parts)
        den = sum(weights)
        out[pillar] = (num / den.where(den > 0)).round(0)
    return out


def live_pillars(scores: pd.DataFrame) -> list[str]:
    return [p for p in config.PILLARS if p in scores and scores[p].notna().mean() >= config.LIVE_PILLAR_SHARE]


def coverage(scores: pd.DataFrame) -> pd.Series:
    """Share of live pillars a town has data for (1.0 = complete)."""
    live = live_pillars(scores)
    if not live:
        return pd.Series(0.0, index=scores.index)
    return scores[live].notna().sum(axis=1) / len(live)


def overall(scores: pd.DataFrame, weights: dict[str, float] | None = None) -> pd.Series:
    """Weighted mean over live pillars, only for towns that have all of them (mirrors the site)."""
    live = live_pillars(scores)
    weights = weights or {p: 1.0 for p in live}
    complete = scores[live].notna().all(axis=1)
    num = sum(scores[p].astype(float) * weights.get(p, 0) for p in live)
    den = sum(weights.get(p, 0) for p in live) or 1
    return (num / den).round(0).where(complete)
