# RetireWhere ([retirewhere.in](https://retirewhere.in))

An interactive map that ranks Indian towns for retirement on measured data, with user-set priorities and a source and date behind every number.

**Status (Dec 2026):** v0.2. 228 towns scored on **clean air** (CPCB daily bulletins, Oct 2025 to Oct 2026), **safety** (NCRB registered crime per lakh in the town's district, 2023–2024) and **town size** (interim crowding proxy). Healthcare, climate and cost fetchers are written but not yet run; the site shows those pillars as gaps until they are.

## Layout

```
pipeline/            Python data pipeline (deterministic scoring + LangGraph orchestration)
  retire/
    air.py           CPCB AQI indicators (12-month window, 3-year monthly profile)
    safety.py        NCRB district crime per lakh (violent, property); town -> district by point-in-polygon
    towns.py         CPCB city -> GeoNames coordinates + state; ambiguous matches go to review
    climate.py       Open-Meteo ERA5 history -> hot days, muggy days, cold nights   (run locally)
    healthcare.py    OSM hospitals within 15/30 km via Overpass                    (run locally)
    cost.py          Monthly budget from data/manual/cost_inputs.csv (human-collected)
    score.py         Fixed-benchmark scoring (percentile only for crime); coverage rule; no LLM
    pages.py         Static crawlable pages: /town/<id>/, /state/<id>/, /towns/, sitemap.xml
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

# Safety (only after adding towns): needs a checkout of the district data
git clone --depth 1 https://github.com/hahaharshil/india-crime-atlas /tmp/atlas
python -m retire prepare-safety /tmp/atlas && python -m retire build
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

## Deploy (Cloudflare Workers static assets, same as aerorisk)

`wrangler.jsonc` serves `./site` as static assets. Two workflows:

- `deploy.yml`: tests and deploys on every push to `main`; Mondays it refreshes AQI first. Finishes in a few minutes.
- `collect-data.yml`: nightly, the slow downloads. Climate (Open-Meteo, resumable and paced under the free limits, so the first fill takes two nights) and hospitals (all of India from OpenStreetMap in one request, refreshed on the 1st). Commits `pipeline/data/derived/` and starts a deploy. Run it by hand from Actions → collect-data → Run workflow.

One-time setup:

1. **API token:** Cloudflare dashboard → My Profile → API Tokens → Create Token → template **Edit Cloudflare Workers** → limit to your account (and later your zone) → create, copy.
2. **Account ID:** Cloudflare dashboard → Workers & Pages → right-hand column, **Account ID**.
3. **GitHub → repo Settings → Secrets and variables → Actions:**
   - Secrets: `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID`
   - Variables (optional): `GA_MEASUREMENT_ID` (Google Analytics 4, e.g. `G-XXXXXXX`), `UMAMI_WEBSITE_ID`, `CF_BEACON_TOKEN`
4. Run **Actions → build-and-deploy → Run workflow**. The site appears at `https://retire-india.<your-subdomain>.workers.dev`.

Connecting retirewhere.in (routes are already in `wrangler.jsonc`):

1. Cloudflare → **Add a domain** → `retirewhere.in` → **Free** plan. Delete any imported parking `A`/`CNAME` records for `@` and `www`.
2. At the registrar: replace its nameservers with the two `*.ns.cloudflare.com` ones Cloudflare shows; turn DNSSEC off there until Cloudflare says the zone is active.
3. When the "domain is now active" email arrives, run **Actions → build-and-deploy**. The Worker attaches `retirewhere.in` and `www.retirewhere.in` itself.
4. Rules → Redirect Rules → **Redirect from WWW to root**. Optionally re-enable DNSSEC from Cloudflare (DNS → Settings) and add the DS record at the registrar.
5. Then set `workers_dev` to `false`, drop `CF_BEACON_TOKEN` (Web Analytics auto-setup covers the zone), and submit `https://retirewhere.in/sitemap.xml` to Google Search Console and Bing Webmaster Tools.

Local preview: `cd site && python -m http.server 8000`, or `npx wrangler dev`.

## Map and boundaries

Production uses OpenFreeMap vector tiles. The client **removes all boundary layers**: under India's 2021 geospatial guidelines, political maps must use Survey of India boundaries, which OSM-based tiles do not guarantee. The site shows towns only, with no borders. If tiles fail to load, towns are drawn on a plain background with labels for the largest cities.

## UX decisions (from research)

- Map first on every screen; standard 15 px type (browser zoom handles larger text); dark theme with a teal accent, following the owner's reference.
- Desktop: docked ranked-list panel beside a full-height map, synced (hover highlights, click opens the town).
- Phone: map on top, ranked list in a bottom sheet below it (not overlapping, so the map never hides behind it); tap to expand.
- Ranking changes are announced to screen readers (avoids "change blindness").
- Missing data is shown as a hatched gap with an explanation, never as a zero or an estimate.

## Roadmap

- [x] Safety pillar from NCRB district data
- [ ] Run climate and healthcare fetchers; review OSM hospital coverage in 10 known towns
- [ ] Resolve the 41-town review queue
- [ ] Replace population with WorldPop/GHSL density for crowding
- [ ] Cost inputs for 15 metros + resident checks; then scale by CPI
- [ ] Static per-town pages for SEO (`/town/<id>/`)
- [ ] LangGraph nodes: grounded town summaries with a critic, read-only research agent
- [ ] Domain, analytics, launch
