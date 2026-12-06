"""CLI: python -m retire <command>

  fetch-air          download the latest CPCB bulletin archive
  prepare-safety DIR  map towns to districts and extract NCRB district crime (DIR = india-crime-atlas checkout)
  fetch-airports     refresh the OurAirports list of Indian airports with scheduled flights
  fetch-climate      Open-Meteo 2024-2025 daily weather per town (resumable, paced under free limits)
  fetch-healthcare   all OpenStreetMap hospitals in India in one request, summarised per town
  build              resolve towns, score, validate, write site/data/towns.json
  graph              same as build, orchestrated by LangGraph
  review             print the towns waiting for a human decision
"""
from __future__ import annotations

import sys

import pandas as pd
import requests

from . import airports, build, climate, config, healthcare, safety


def fetch_air() -> None:
    config.RAW.mkdir(parents=True, exist_ok=True)
    r = requests.get(config.AQI_BULLETINS_URL, timeout=120)
    r.raise_for_status()
    config.AQI_BULLETINS_FILE.write_bytes(r.content)
    print(f"saved {len(r.content) / 1e6:.1f} MB to {config.AQI_BULLETINS_FILE}")


def scored_towns() -> pd.DataFrame:
    payload = build.previous_payload() or build.run(publish=True)
    return pd.DataFrame([{"id": t["id"], "lat": t["lat"], "lon": t["lon"]} for t in payload["towns"]])


def main(argv: list[str]) -> None:
    cmd = argv[0] if argv else "build"
    if cmd == "fetch-air":
        fetch_air()
    elif cmd == "prepare-safety":
        ing = build.ingest()
        towns, _ = build.resolve(ing["cpcb_names"])
        safety.prepare(argv[1], towns)
    elif cmd == "fetch-airports":
        airports.fetch()
    elif cmd == "fetch-climate":
        missing = climate.fetch_all(scored_towns())
        print(f"::notice::climate towns still missing: {missing}")
    elif cmd == "fetch-healthcare":
        healthcare.fetch_all(scored_towns())
    elif cmd == "build":
        p = build.run()
        print(f"wrote {p['meta']['town_count']} towns; {p['meta']['review_count']} waiting for review")
    elif cmd == "graph":
        from . import graph
        graph.run(ask_human="--ask" in argv)
    elif cmd == "review":
        print(pd.read_csv(config.REVIEW_QUEUE_FILE).to_string(index=False))
    else:
        print(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
