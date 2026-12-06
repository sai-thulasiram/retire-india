"""Monthly budget for a retired couple, from data/manual/cost_inputs.csv.

There is no clean open source for small-town living costs, so this pillar is
built from inputs you collect (licensed data, resident interviews, user
corrections). Every row carries a source and an as-of date. Towns without a
row simply have no cost score: nothing is guessed.

Columns (monthly INR, low and high):
  town_id, rent_low, rent_high, food_low, food_high, utilities_low, utilities_high,
  help_low, help_high, transport_low, transport_high, health_ins_low, health_ins_high,
  source, as_of
"""
from __future__ import annotations

import pandas as pd

from . import config

ITEMS = ["rent", "food", "utilities", "help", "transport", "health_ins"]


def indicators() -> pd.DataFrame:
    if not config.COST_INPUTS_FILE.exists():
        return pd.DataFrame()
    df = pd.read_csv(config.COST_INPUTS_FILE)
    if df.empty:
        return pd.DataFrame()
    df["budget_low"] = sum(df[f"{i}_low"] for i in ITEMS)
    df["budget_high"] = sum(df[f"{i}_high"] for i in ITEMS)
    df["budget_mid"] = ((df.budget_low + df.budget_high) / 2).round(-2)
    return df.set_index("town_id")
