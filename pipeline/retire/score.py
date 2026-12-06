"""Deterministic scoring: percentile rank of each indicator, weighted into pillars.

No LLM is involved here. Same inputs -> same scores.
"""
from __future__ import annotations

import pandas as pd

from . import config


def pct(series: pd.Series, direction: int) -> pd.Series:
    """0-100 percentile among towns that have a value; 100 = best."""
    r = series.rank(pct=True, method="average")
    if direction < 0:
        r = 1 - r + (1 / series.notna().sum())  # best (lowest) gets 100
    return (r.clip(0, 1) * 100).round(0)


def pillar_scores(df: pd.DataFrame) -> pd.DataFrame:
    out = pd.DataFrame(index=df.index)
    for pillar, inds in config.INDICATORS.items():
        parts, weights = [], []
        for col, direction, w in inds:
            if col in df and df[col].notna().any():
                parts.append(pct(df[col], direction) * w)
                weights.append(df[col].notna() * w)
        if not parts:
            out[pillar] = pd.NA
            continue
        num = sum(p.fillna(0) for p in parts)
        den = sum(weights)
        out[pillar] = (num / den.where(den > 0)).round(0)
    return out


def overall(scores: pd.DataFrame, weights: dict[str, float] | None = None) -> pd.Series:
    """Weighted mean over the pillars a town actually has (mirrors the site's JS)."""
    weights = weights or {p: 1.0 for p in config.PILLARS}
    num = sum(scores[p].fillna(0).astype(float) * w for p, w in weights.items() if p in scores)
    den = sum(scores[p].notna().astype(float) * w for p, w in weights.items() if p in scores)
    return (num / den.where(den > 0)).round(0)
