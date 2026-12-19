"""CLI: python -m retire <command>

  fetch-air          download the CPCB bulletin archive and the station AQI that covers the days after it
  air-age            print how many days old the newest published air reading is
  prepare-safety DIR MAPS  map towns to districts, extract NCRB district crime and put split districts back
                     together (DIR = india-crime-atlas checkout, MAPS = datameet/maps checkout)
  fetch-airports     refresh the OurAirports list of Indian airports with scheduled flights
  fetch-climate      Open-Meteo 2024-2025 daily weather per town (resumable, paced under free limits)
  fetch-healthcare   all OpenStreetMap hospitals in India (Geofabrik extract), summarised per town
  build [--force]    resolve towns, score, validate, write site/data/towns.json
                     (--force skips the checks against the previous build)
  graph              same as build, orchestrated by LangGraph
  review             print the towns waiting for a human decision
"""
from __future__ import annotations

import sys
from datetime import date

import pandas as pd
import requests

from . import airports, build, climate, config, healthcare, safety


def fetch_air() -> None:
    config.RAW.mkdir(parents=True, exist_ok=True)
    for url, path in ((config.AQI_BULLETINS_URL, config.AQI_BULLETINS_FILE),
                      (config.AQI_STATIONS_URL, config.AQI_STATIONS_FILE)):
        r = requests.get(url, timeout=120)
        r.raise_for_status()
        path.write_bytes(r.content)
        print(f"saved {len(r.content) / 1e6:.1f} MB to {path}")


def air_age(today: date | None = None) -> int:
    newest = build.previous_payload()["meta"]["air"]["window_end"]
    return ((today or date.today()) - date.fromisoformat(newest)).days


def scored_towns() -> pd.DataFrame:
    payload = build.previous_payload() or build.run(publish=True)
    return pd.DataFrame([{"id": t["id"], "lat": t["lat"], "lon": t["lon"]} for t in payload["towns"]])


def main(argv: list[str]) -> None:
    cmd = argv[0] if argv else "build"
    if cmd == "fetch-air":
        fetch_air()
    elif cmd == "air-age":
        print(air_age())
    elif cmd == "prepare-safety":
        ing = build.ingest()
        towns, _ = build.resolve(ing["cpcb_names"])
        safety.prepare(argv[1], towns, argv[2])
    elif cmd == "fetch-airports":
        airports.fetch()
    elif cmd == "fetch-climate":
        missing = climate.fetch_all(scored_towns())
        print(f"::notice::climate towns still missing: {missing}")
    elif cmd == "fetch-healthcare":
        healthcare.fetch_all(scored_towns())
    elif cmd == "build":
        p = build.run(force="--force" in argv)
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
