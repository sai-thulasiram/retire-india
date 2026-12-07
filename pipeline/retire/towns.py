"""Resolve CPCB city names to coordinates (GeoNames) and states.

Matching rules, most to least trusted:
  1. human override in data/manual/town_overrides.csv
  2. exact primary-name match, one candidate (or one clearly dominant by population)
  3. alternate-name match, same rule
Anything ambiguous or unmatched goes to the review queue instead of being guessed.
The state of a CPCB city comes from the CPCB station list; GeoNames admin1 codes
are mapped to state names by majority vote over confident matches (data-derived).
"""
from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass, asdict

import pandas as pd

from . import config

DOMINANCE = 3.0  # top candidate must be this many times bigger than the next


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", str(s))
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]", "", s.lower())


def slug(s: str) -> str:
    s = unicodedata.normalize("NFKD", str(s))
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")


def split_hint(name: str) -> tuple[str, str | None]:
    m = re.match(r"^(.*?)\s*\((.+)\)\s*$", name)
    return (m.group(1), m.group(2)) if m else (name, None)


@dataclass
class Town:
    id: str
    name: str
    cpcb_name: str
    state: str | None
    lat: float
    lon: float
    population: int
    geonameid: int
    match: str  # override | exact | alias


def load_geonames() -> list[dict]:
    import geonamescache

    gc = geonamescache.GeonamesCache(min_city_population=15000)
    return [c for c in gc.get_cities().values() if c["countrycode"] == "IN"]


def build_index(cities: list[dict]):
    primary, alias = defaultdict(list), defaultdict(list)
    for c in cities:
        primary[norm(c["name"])].append(c)
        for a in c.get("alternatenames") or []:
            if a.isascii():
                alias[norm(a)].append(c)
    return primary, alias


def pick(cands: list[dict]) -> dict | None:
    uniq = {c["geonameid"]: c for c in cands}.values()
    ranked = sorted(uniq, key=lambda c: c["population"], reverse=True)
    if not ranked:
        return None
    if len(ranked) == 1 or ranked[0]["population"] >= DOMINANCE * ranked[1]["population"]:
        return ranked[0]
    return None


def load_overrides() -> pd.DataFrame:
    if config.TOWN_OVERRIDES_FILE.exists():
        return pd.read_csv(config.TOWN_OVERRIDES_FILE)
    return pd.DataFrame(columns=["cpcb_name", "name", "state", "lat", "lon", "population", "note"])


def resolve(cpcb_names: list[str], cities: list[dict] | None = None):
    """Return (towns, review_rows)."""
    cities = cities if cities is not None else load_geonames()
    primary, alias = build_index(cities)
    states = pd.read_csv(config.CITY_STATE_FILE)
    state_of = dict(zip(states.City, states.State))
    overrides = load_overrides().set_index("cpcb_name") if len(load_overrides()) else None

    towns: list[Town] = []
    review: list[dict] = []
    taken: dict[int, str] = {}

    # pass 1: overrides and exact primary-name matches claim their GeoNames ids first
    pending = []
    for raw in sorted(set(cpcb_names)):
        if overrides is not None and raw in overrides.index:
            o = overrides.loc[raw]
            pop = o.get("population")
            towns.append(Town(slug(o["name"] if isinstance(o["name"], str) else raw), o["name"], raw,
                              o.get("state"), float(o["lat"]), float(o["lon"]),
                              int(pop) if pd.notna(pop) else 0, -1, "override"))
            continue
        base, hint = split_hint(raw)
        if hint:
            review.append({"cpcb_name": raw, "reason": "name has a qualifier; needs a human to confirm location"})
            continue
        c = pick(primary.get(norm(base), []))
        if c and c["geonameid"] not in taken:
            taken[c["geonameid"]] = raw
            towns.append(_town(raw, base, c, state_of.get(raw), "exact"))
        else:
            pending.append((raw, base))

    # pass 2: alternate names, never stealing an id already claimed
    for raw, base in pending:
        cands = primary.get(norm(base), []) + alias.get(norm(base), [])
        c = pick(cands)
        if not c:
            reason = "no GeoNames city >= 15k population" if not cands else "several similar-sized candidates"
            review.append({"cpcb_name": raw, "reason": reason})
        elif c["geonameid"] in taken:
            review.append({"cpcb_name": raw, "reason": f"alias points at {c['name']}, already used by {taken[c['geonameid']]}"})
        else:
            taken[c["geonameid"]] = raw
            towns.append(_town(raw, base, c, state_of.get(raw), "alias"))

    towns, mismatched = _fill_states(towns, cities)
    review.extend(mismatched)
    return towns, review


def _town(raw: str, base: str, c: dict, state: str | None, how: str) -> Town:
    return Town(slug(base), base, raw, state, round(c["latitude"], 4), round(c["longitude"], 4),
                int(c["population"]), int(c["geonameid"]), how)


def _fill_states(towns: list[Town], cities: list[dict]) -> tuple[list[Town], list[dict]]:
    """Learn admin1 code -> state from towns whose state is known; fill the rest.

    A town whose CPCB state disagrees with the state of the matched GeoNames
    city is a wrong match (e.g. the other Bilaspur) and goes to review.
    """
    admin = {c["geonameid"]: c.get("admin1code") for c in cities}
    votes: dict[str, Counter] = defaultdict(Counter)
    for t in towns:
        if t.state and t.geonameid in admin:
            votes[admin[t.geonameid]][t.state] += 1
    code_state = {k: v.most_common(1)[0][0] for k, v in votes.items()}
    kept, review = [], []
    for t in towns:
        geo_state = code_state.get(admin.get(t.geonameid))
        if t.match != "override" and t.state and geo_state and t.state != geo_state:
            review.append({"cpcb_name": t.cpcb_name,
                           "reason": f"CPCB says {t.state}, matched city is in {geo_state}"})
            continue
        if not t.state:
            t.state = geo_state
        kept.append(t)
    return kept, review


def towns_frame(towns: list[Town]) -> pd.DataFrame:
    df = pd.DataFrame([asdict(t) for t in towns])
    df["log_population"] = df.population.map(lambda p: math.log10(p) if p and p > 0 else float("nan"))
    # ids must be unique for URLs
    dup = df.id.duplicated(keep=False)
    df.loc[dup, "id"] = df.loc[dup].apply(lambda r: f"{r.id}-{slug(r.state or 'in')}", axis=1)
    return df
