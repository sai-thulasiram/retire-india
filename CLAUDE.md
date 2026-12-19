# CLAUDE.md: start here

RetireWhere (https://retirewhere.in) ranks Indian towns for retirement on measured data. Owner: Sai (GitHub sai-thulasiram). He prefers direct, technically rigorous answers and blunt critique.

## Before any work
1. Read `SPEC.md`. It is the single source of truth: product rules, data sources, scoring, site, pipeline, known issues (§7), agreed plans (§8) and backlog (§9).
2. Check open GitHub issues: `gh api repos/sai-thulasiram/retire-india/issues --jq '.[] | "\(.number) \(.title)"'`. (`gh issue list` uses GraphQL, which cloud sessions block.) Each issue cites a SPEC section; #1 is the top priority.
3. `git pull`. The nightly `collect-data` bot commits to `main`, so rebase before pushing.

## Rules that must never break
- **No guessed numbers.** Missing data is shown as a gap, never as zero, an average or an LLM estimate. Estimates (cost) are labelled, with their method and confidence.
- **No ranking on less evidence.** A town is ranked only with every live pillar. A pillar is live once 90% of towns have it (`LIVE_PILLAR_SHARE`).
- **Fixed benchmarks** (`config.INDICATORS`), so scores don't move when towns are added. Percentiles only where no standard exists (crime).
- **Source and date on every figure.** Add new sources to `config.SOURCES` and `DATA_LICENSES.md`.
- **Deterministic scoring.** No LLM in any number.
- **No political boundaries on the map.**
- **Never guess a town match.** Uncertain matches go to `review_queue.csv`; fixes go in `data/manual/town_overrides.csv`.

## Workflow
```bash
cd pipeline && pip install -r requirements.txt
python -m retire fetch-air && python -m retire build   # rebuild site/data + static pages
python -m pytest -q                                     # must pass before every push
cd ../site && python -m http.server 8000                # local preview
```
- **Pushing to `main` deploys live** (GitHub Actions → Cloudflare Workers). Push only tested, finished work.
- **Commit the regenerated `site/`** (towns.json, town/, state/, towns/, sitemap.xml) with the code change.
- **Update `SPEC.md` in the same commit** as any change to scoring, sources, pages or workflows, and add a change-log line (§10).
- **Slow downloads** (hospitals, climate) run in `.github/workflows/collect-data.yml`, not locally or in `deploy.yml`. Derived results are committed under `pipeline/data/derived/`.
- **The cloud sandbox can't reach most data hosts** (Geofabrik, Overpass, Open-Meteo, and often the live site). Test parsers on small samples, and let CI do the real fetch.
- **This session's GitHub token can't trigger workflows** (HTTP 403). Ask Sai to run them from Actions.

## Layout
- `pipeline/retire/`
  - `config.py`: everything tunable
  - `air.py`, `safety.py`, `healthcare.py`, `climate.py`, `airports.py`, `cost.py`: one module per pillar
  - `score.py`
  - `towns.py`: matching
  - `build.py`: the pipeline
  - `graph.py`: the same steps as a LangGraph graph
  - `pages.py`: static pages
- `pipeline/data/`
  - `manual/`: hand-maintained inputs
  - `derived/`: committed outputs of the slow fetches
  - `raw/`: downloads, not committed
- `site/`: static front end
  - `app.js` does client-side weighting
  - generated: `data/towns.json` and the static pages
- `.github/workflows/`
  - `deploy.yml`: push, Monday AQI refresh, deploy
  - `collect-data.yml`: nightly slow fetches

## Done means
Tests pass → site rebuilt → SPEC.md updated → pushed → deploy run green (`gh run list -L 3`). Report what changed and anything Sai must do by hand.
