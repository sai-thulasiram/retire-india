# RetireMap India (working title)

An interactive map that ranks Indian towns for retirement on measured data, with user-set priorities and a source and date behind every number.

**Status (Dec 2026):** v0.1. 228 towns scored on **clean air** (CPCB daily bulletins, Oct 2025 to Oct 2026) and **town size** (interim crowding proxy). Healthcare, climate and cost fetchers are written but not yet run; the site shows those pillars as gaps until they are.

## Layout

```
pipeline/            Python data pipeline (deterministic scoring + LangGraph orchestration)
  retire/
    air.py           CPCB AQI indicators (12-month window, 3-year monthly profile)
    towns.py         CPCB city -> GeoNames coordinates + state; ambiguous matches go to review
    climate.py       Open-Meteo ERA5 history -> hot days, muggy days, cold nights   (run locally)
    healthcare.py    OSM hospitals within 15/30 km via Overpass                    (run locally)
    cost.py          Monthly budget from data/manual/cost_inputs.csv (human-collected)
    score.py         Percentile scoring; no LLM anywhere in scoring
    build.py         ingest -> resolve -> compute -> validate -> export
    graph.py         Same steps as a LangGraph StateGraph with a human-review interrupt
  data/manual/       town_overrides.csv (HITL fixes), cost_inputs.csv, cpcb_city_state.csv
  data/processed/    review_queue.csv (towns waiting for a human)
  tests/
site/                Static site, no build step (Cloudflare Pages output directory)
  index.html, app.js, styles.css, data/towns.json, _headers
.github/workflows/   Weekly refresh: fetch AQI, test, rebuild, commit (Pages redeploys)
```

## Run the pipeline

```bash
cd pipeline
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python -m retire fetch-air          # ~22 MB CSV from GitHub
python -m retire build              # or: python -m retire graph   (LangGraph)
python -m retire review             # towns needing a human decision
python -m pytest -q

# Next pillars (slow, cached, polite to free APIs):
python -m retire fetch-climate      # ~230 calls to Open-Meteo, 1 s apart
python -m retire fetch-healthcare   # ~230 Overpass queries, 2 s apart
python -m retire build
```

### Human-in-the-loop town matching

Names with qualifiers ("Aurangabad (Bihar)"), towns under 15,000 people in GeoNames, and matches whose state disagrees with CPCB (for example the wrong Sagar) are never guessed. They land in `data/processed/review_queue.csv`. Add a row to `data/manual/town_overrides.csv` with verified coordinates and rebuild. `python -m retire graph --ask` pauses at an `interrupt()` for the same review.

## Preview the site locally

```bash
cd site && python -m http.server 8000   # open http://localhost:8000
```

## Deploy (Cloudflare Pages)

1. Push this repo to GitHub (`sai-thulasiram/retire-india`, or rename `REPO` in `site/app.js`).
2. Cloudflare dashboard → Workers & Pages → Create → Pages → Connect to Git → pick the repo.
3. Framework preset: **None**. Build command: *(empty)*. Build output directory: **`site`**.
4. Add the custom domain under the Pages project → Custom domains (domain decision pending).
5. Add Umami (or Cloudflare Web Analytics) script tag to `site/index.html`.

The weekly GitHub Action commits fresh `towns.json`; each push redeploys Pages.

## Map and boundaries

Production uses OpenFreeMap vector tiles. The client **removes all boundary layers**: under India's 2021 geospatial guidelines, political maps must use Survey of India boundaries, which OSM-based tiles do not guarantee. The site shows towns only, with no borders. If tiles fail to load, towns are drawn on a plain background with labels for the largest cities.

## UX decisions (from research)

- 18 px base type, 1.55 line height, 48 px tap targets, an A+ text-size toggle: older-adult guidance favours 16 px+ text and 44–48 px targets.
- Desktop: ranked list and map side by side, synced (hover highlights, click opens the town).
- Phone: list first, map on demand, with cooperative gestures so the map never traps page scrolling.
- Ranking changes are announced to screen readers (avoids "change blindness").
- Missing data is shown as a hatched gap with an explanation, never as a zero or an estimate.

## Roadmap

- [ ] Run climate and healthcare fetchers; review OSM hospital coverage in 10 known towns
- [ ] Resolve the 41-town review queue
- [ ] Replace population with WorldPop/GHSL density for crowding
- [ ] Cost inputs for 15 metros + resident checks; then scale by CPI
- [ ] Static per-town pages for SEO (`/town/<id>/`)
- [ ] LangGraph nodes: grounded town summaries with a critic, read-only research agent
- [ ] Domain, analytics, launch
