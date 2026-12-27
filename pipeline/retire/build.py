"""Plain-Python pipeline steps. graph.py wires the same steps into LangGraph."""
from __future__ import annotations

import json
import math
from datetime import date

import pandas as pd

from . import air, airports, climate, config, cost, healthcare, safety, score, towns as towns_mod


def ingest() -> dict:
    df = air.load_bulletins()
    return {"bulletins": df, "cpcb_names": sorted(df.city.unique())}


def resolve(cpcb_names: list[str]) -> tuple[pd.DataFrame, list[dict]]:
    t, review = towns_mod.resolve(cpcb_names)
    return towns_mod.towns_frame(t), review


def compute(bulletins: pd.DataFrame, towns: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    a, air_meta = air.indicators(bulletins)
    df = towns.merge(a, left_on="cpcb_name", right_index=True, how="inner")  # v1 = towns with measured air
    df = df.set_index("id")
    for mod in (safety, airports, climate, healthcare):
        ind = mod.indicators(df.reset_index())
        if len(ind):
            df = df.join(ind, how="left")
    c = cost.indicators()
    if len(c):
        df = df.join(c[["budget_low", "budget_mid", "budget_high", "source", "as_of"]]
                     .rename(columns={"source": "cost_source", "as_of": "cost_as_of"}), how="left")
    scores = score.pillar_scores(df)
    df = df.join(scores.add_prefix("score_"))
    df["coverage"] = score.coverage(scores).round(2)
    df["overall_default"] = score.overall(scores)
    df.attrs["live"] = score.live_pillars(scores)
    return df, air_meta


def validate(df: pd.DataFrame, previous: dict | None = None) -> list[str]:
    """Return a list of problems; an empty list means safe to publish."""
    problems = []
    if len(df) < 50:
        problems.append(f"only {len(df)} towns scored; expected 150+")
    if df.lat.isna().any() or not df.lat.between(6, 37).all() or not df.lon.between(68, 98).all():
        problems.append("coordinates outside India's bounding box")
    if not df.mean_aqi.between(0, 500).all():
        problems.append("AQI outside 0-500")
    if previous:
        was, now = previous["meta"]["air"]["window_end"], df.air_window_end.max()
        if now < was:
            problems.append(f"newest air reading went backwards, {was} -> {now}: a source is missing or truncated "
                            "(`python -m retire build --force` to publish anyway)")
        old = {t["id"]: t for t in previous.get("towns", [])}
        jumps = [i for i, r in df.iterrows()
                 if i in old and old[i]["pillars"]["air"]["score"] is not None
                 and abs(r.score_air - old[i]["pillars"]["air"]["score"]) > 30]
        if len(jumps) > 0.2 * len(df):
            problems.append(f"{len(jumps)} towns moved > 30 air points since last build")
    return problems


def _clean(v):
    if v is None:
        return None
    if isinstance(v, float) and math.isnan(v):
        return None
    if hasattr(v, "item"):
        v = v.item()
    try:
        if pd.isna(v):
            return None
    except (TypeError, ValueError):
        pass
    return v


def _list(v):
    """List columns come back from Parquet as numpy arrays; JSON needs lists."""
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return None
    if hasattr(v, "tolist"):
        v = v.tolist()
    return [_clean(x) if not isinstance(x, dict) else {k: _clean(y) for k, y in x.items()} for x in v]


def to_json(df: pd.DataFrame, air_meta: dict, review: list[dict]) -> dict:
    out = []
    for tid, r in df.iterrows():
        g = r.get
        pillars = {
            "air": {
                "score": _clean(g("score_air")), "method": "measured",
                "mean_aqi": _clean(g("mean_aqi")), "bad_days": _clean(g("bad_days")),
                "worst_month": _clean(g("worst_month")), "worst_month_aqi": _clean(g("worst_month_aqi")),
                "coverage_days": _clean(g("coverage_days")), "monthly": _list(g("monthly")),
                "window_start": _clean(g("air_window_start")), "window_end": _clean(g("air_window_end")),
                "station_days": _clean(g("air_station_days")) or 0,
                "drivers": {"days": _clean(g("drivers_days")) or 0,
                            **{k: _clean(g(f"drivers_{k}")) for k in ("pm10", "pm25", "o3")},
                            "months": _list(g("drivers_months")) or []},
                "stale": bool(_clean(g("air_stale")) or False),
            },
            "crowding": {
                "score": _clean(g("score_crowding")), "method": "interim",
                "population": _clean(g("population")) or None,
            },
            "safety": None, "healthcare": None, "airport": None, "climate": None, "cost": None,
        }
        if _clean(g("district")) is not None:
            pillars["safety"] = {
                "note": _clean(g("safety_note")),
                "score": _clean(g("score_safety")), "method": "registered",
                "district": _clean(g("district")), "violent_rate": _clean(g("violent_rate")),
                "property_rate": _clean(g("property_rate")), "murder_rate": _clean(g("murder_rate")),
                "years": "2023-2024", "pop_base": "Census 2011",
            }
        if _clean(g("hot_days")) is not None:
            pillars["climate"] = {
                "score": _clean(g("score_climate")), "method": "modelled",
                "hot_days": _clean(g("hot_days")), "heat_stress_days": _clean(g("heat_stress_days")),
                "period": _clean(g("climate_period")),
                "cold_nights": _clean(g("cold_nights")), "rain_mm": _clean(g("rain_mm")),
                "tmax_monthly": _list(g("tmax_monthly")), "tmin_monthly": _list(g("tmin_monthly")),
            }
        if _clean(g("hospitals_30km")) is not None:
            pillars["healthcare"] = {
                "score": _clean(g("score_healthcare")), "method": "mapped",
                "hospitals_15km": _clean(g("hospitals_15km")), "hospitals_30km": _clean(g("hospitals_30km")),
                "nearest_km": _clean(g("hospital_nearest_km")), "emergency_15km": _clean(g("emergency_15km")),
                "nearby": _list(g("nearby")), "as_of": _clean(g("health_as_of")),
            }
        if _clean(g("airport_km")) is not None:
            pillars["airport"] = {
                "score": _clean(g("score_airport")), "method": "straight-line",
                "km": _clean(g("airport_km")), "name": _clean(g("airport_name")), "iata": _clean(g("airport_iata")),
                "major_km": _clean(g("major_airport_km")), "major_name": _clean(g("major_airport_name")),
                "major_iata": _clean(g("major_airport_iata")),
            }
        if _clean(g("budget_mid")) is not None:
            pillars["cost"] = {
                "score": _clean(g("score_cost")), "method": "estimate",
                "budget_low": _clean(g("budget_low")), "budget_mid": _clean(g("budget_mid")),
                "budget_high": _clean(g("budget_high")),
                "source": _clean(g("cost_source")), "as_of": _clean(g("cost_as_of")),
            }
        out.append({
            "id": tid, "name": r["name"], "cpcb_name": r.cpcb_name, "state": _clean(r.state),
            "lat": float(r.lat), "lon": float(r.lon), "match": r.match, "pillars": pillars,
            "coverage": _clean(g("coverage")),
        })
    out.sort(key=lambda t: t["name"])
    return {
        "meta": {
            "generated": date.today().isoformat(),
            "air": air_meta,
            "sources": config.SOURCES,
            "pillars": config.PILLARS,
            "live_pillars": df.attrs.get("live", []),
            "benchmarks": {p: [{"indicator": c, "best": b[0] if b else None, "worst": b[1] if b else None,
                                "method": "fixed benchmark" if b else "percentile"} for c, _, _, b in inds]
                           for p, inds in config.INDICATORS.items()},
            "town_count": len(out),
            "review_count": len(review),
        },
        "towns": out,
    }


def keep_date_if_unchanged(payload: dict, previous: dict | None) -> dict:
    """`generated` is the date the data last changed, not the date of the last run. With nothing new,
    every output is byte-identical, so the nightly job has nothing to commit or deploy."""
    if previous:
        same = json.loads(json.dumps(payload))
        same["meta"]["generated"] = previous["meta"].get("generated")
        if same == previous:
            payload["meta"]["generated"] = previous["meta"]["generated"]
    return payload


def export(payload: dict, review: list[dict]) -> None:
    payload = keep_date_if_unchanged(payload, previous_payload())
    config.SITE_DATA.mkdir(parents=True, exist_ok=True)
    config.PROCESSED.mkdir(parents=True, exist_ok=True)
    (config.SITE_DATA / "towns.json").write_text(json.dumps(payload, separators=(",", ":"), ensure_ascii=False))
    pd.DataFrame(review).to_csv(config.REVIEW_QUEUE_FILE, index=False)
    from . import pages
    n = pages.build_all()
    print(f"pages: wrote {n} crawlable URLs and sitemap.xml")


def previous_payload() -> dict | None:
    p = config.SITE_DATA / "towns.json"
    return json.loads(p.read_text()) if p.exists() else None


def run(publish: bool = True, force: bool = False) -> dict:
    ing = ingest()
    towns, review = resolve(ing["cpcb_names"])
    df, air_meta = compute(ing["bulletins"], towns)
    problems = validate(df, None if force else previous_payload())
    if problems:
        raise SystemExit("validation failed:\n- " + "\n- ".join(problems))
    payload = to_json(df, air_meta, review)
    if publish:
        export(payload, review)
    return payload
