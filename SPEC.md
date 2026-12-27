# RetireWhere: product and technical spec

**Site:** https://retirewhere.in · **Repo:** github.com/sai-thulasiram/retire-india · **Owner:** Sai
**Status:** v0.3, live. 281 towns, 280 ranked on 6 of 7 pillars (cost not yet live).
**This file is the single source of truth.** Work items are GitHub issues #1–#10, each citing a section below. New sessions: read CLAUDE.md first. Update it in the same commit as any change to scoring, data sources, pages or workflows. README.md covers only how to run and deploy.

---

## 1. Product

### 1.1 Purpose
An interactive, map-first site that ranks Indian towns for retirement on **measured** data. Users set their own priorities, and every number shows its source and date.

### 1.2 Users
- Indians aged 55+ planning where to live after retirement, and their adult children helping them decide.
- Returning NRIs choosing a base in India.
- Central government pensioners, for whom CGHS coverage decides the shortlist (planned, §8).

### 1.3 Principles (non-negotiable)
1. **No guessed numbers.** Missing data is shown as a gap with an explanation, never as zero, an average or an LLM estimate. Estimates (cost, §8.2) are labelled as estimates, with their method and confidence.
2. **No ranking on less evidence.** A town is ranked only if it has every live pillar (§3.2). Incomplete towns are listed separately and drawn as hollow circles on the map.
3. **Stable scores.** Fixed benchmarks, not ranks against other towns, so adding a town does not move anyone else's score. The only exception is crime, which has no national standard (§3.1).
4. **Source and date on every figure.** Shown on town pages and in `towns.json` meta.
5. **Deterministic pipeline.** Scoring is plain Python. No LLM is involved in any number.
6. **No political boundaries on the map** (India's 2021 geospatial guidelines require Survey of India boundaries; OSM-based tiles do not guarantee them).

### 1.4 Non-goals (for now)
User reviews or forums. Real-estate listings. Neighbourhood-level detail inside a city. Monetisation.

---

## 2. Towns

### 2.1 Where the list comes from
A town is included if it has a **CPCB air-quality monitor** with enough readings (§4.1). Air quality is the anchor pillar, and CPCB coverage is what makes a town comparable.

Funnel, as of Dec 2026: 328 CPCB city names → 255 with readings → 281 towns after merges and overrides → **280 ranked**.

### 2.2 Matching a CPCB name to a place (`towns.py`)
Order of resolution: `town_overrides.csv` → exact GeoNames name (15k and 1k caches) → alias / old spelling.

- **State check:** the CPCB state (from `cpcb_city_state.csv`) must match the GeoNames state. A mismatch goes to review, never to a guess (e.g. the wrong Sagar).
- **Review queue:** `data/processed/review_queue.csv`. A human adds a row to `town_overrides.csv` (19 rows today). `python -m retire graph --ask` pauses at a LangGraph `interrupt()` for the same step.
- **Display names** use current official names (Belagavi, not Belgaum).

### 2.3 Monitors
- `excluded_monitors.csv`: industrial-site and city-neighbourhood monitors that do not represent a town (17 industrial sites, plus Belapur, Ballabgarh, Khora, Panchgaon).
- `monitor_merges.csv`: several monitors become one town, with daily readings averaged (Loni_Ghaziabad + Loni_Dehat → Loni; Ernakulam → Kochi).

### 2.4 Known exclusions
- **Mathura:** never reaches 180 days of readings in any 12-month window.
- **Loni:** last readings in 2019, older than the 4-year limit.
- **Dharwad, Modinagar:** matched to railway-station coordinates with no population, so they have no crowding score and are unranked.
- **Hill stations and Goa** without a CPCB monitor are absent. Possible fix: modelled air (§9).

---

## 3. Scoring

### 3.1 Indicator → pillar → overall
- **Indicator score:** 0–100. Each indicator has a fixed benchmark `(best, worst)`. A value at `best` scores 100, at `worst` scores 0, with linear interpolation in between, clipped.
  - **Exception:** crime rates have `benchmark=None` and are scored as a percentile across towns.
- **Pillar score:** the weighted mean of its indicators, using the weights in `config.INDICATORS`.
- **Overall score:** computed in the browser (`app.js`) as the weighted mean of the live pillar scores, using the user's weights (default 2 each, range 0–4).
  - It is null if the town is missing any live pillar.

### 3.2 Live pillars
A pillar is **live** once at least **90%** of towns have it (`LIVE_PILLAR_SHARE = 0.9`).

- Below 90%, a pillar still shows on town pages but does not affect ranking. This means a half-finished data collection can never unrank towns.
  - It happened once at the old 50% threshold: climate at 61% unranked 110 towns.
- Live now: air, safety, healthcare, airport, crowding, climate. Not live: cost.

### 3.3 Indicators (source of truth: `pipeline/retire/config.py`)

| Pillar | Indicator | Weight | Best → worst | Direction |
|---|---|---|---|---|
| Air | mean_aqi (12-month mean) | 0.5 | 30 → 200 | lower better |
| | bad_days (days/yr AQI > 200) | 0.3 | 0 → 120 | lower |
| | worst_month_aqi | 0.2 | 50 → 300 | lower |
| Safety | violent_rate (murder, rape, kidnapping, robbery per lakh) | 0.6 | percentile | lower |
| | property_rate (theft, burglary per lakh) | 0.4 | percentile | lower |
| Crowding | log10(population) | 1.0 | 5.0 → 6.7 (1 lakh → 50 lakh) | lower |
| Healthcare | hospitals_15km | 0.4 | 30 → 0 | higher |
| | hospitals_30km | 0.3 | 60 → 0 | higher |
| | hospital_nearest_km | 0.3 | 2 → 30 | lower |
| Airport | airport_km (nearest with scheduled flights, straight line) | 0.7 | 20 → 200 | lower |
| | major_airport_km | 0.3 | 50 → 400 | lower |
| Climate | hot_days (≥ 38 °C) | 0.4 | 0 → 90 | lower |
| | heat_stress_days (feels like ≥ 40 °C) | 0.4 | 0 → 120 | lower |
| | cold_nights (≤ 8 °C) | 0.2 | 5 → 90 | lower |
| Cost | budget_mid (₹/month, retired couple) | 1.0 | 25,000 → 1,50,000 | lower |

---

## 4. Data sources

| Pillar | Source | Licence | Period | Refresh | Module |
|---|---|---|---|---|---|
| Air | CPCB daily AQI bulletins via UrbanEmissions.info (`AllIndiaBulletinsMaster2026_openrefined.csv`) | GODL-India | Latest 12 months per town | Nightly fetch; upstream updates by hand, months apart | `air.py` |
| Air, days after the archive ends | CPCB 4 pm station AQI averaged by city, via Vonter/india-cpcb-aqi (`data/cpcb-aqi.parquet`) | ODbL | After the last bulletin in the archive | Nightly fetch; upstream updates irregularly | `air.py` |
| Towns | GeoNames via geonamescache | CC BY 4.0 | — | Static | `towns.py` |
| Town → state | Vonter/india-cpcb-aqi station list | ODbL | — | Static | `cpcb_city_state.csv` |
| Safety | NCRB Crime in India, district tables (via hahaharshil/india-crime-atlas); Census 2011 population | Govt of India | 2023–2024 | Yearly, manual (`prepare-safety`) | `safety.py` |
| Airport | OurAirports | Public domain | — | Manual (`fetch-airports`) | `airports.py` |
| Climate | Open-Meteo historical archive | CC BY 4.0 | 2024-01-01 – 2025-12-31 | Done; reruns only for new towns | `climate.py` |
| Healthcare | OpenStreetMap hospitals: Geofabrik India extract, filtered with osmium-tool | ODbL | Monthly snapshot | 1st of month | `healthcare.py` |
| Cost | Not yet collected (§8.2) | — | — | — | `cost.py` |

### 4.1 Air rules
- **Window:** for each town, the most recent 12-month window with at least **180 days** of readings, stepping back one month at a time for up to 4 years.
- **Older readings:** a window ending more than 60 days before the newest bulletin is flagged `stale`, and the town page says so.
- **Monthly profile:** the average of the 3 years up to the town's last reading.

- **Two sources.** The bulletin archive always wins. Days after it ends come from station AQI: the mean of a city's 4 pm station values, which is how the bulletin is made. Checked on 153,000 city-days from 2025-01 to 2026-10: within 1 AQI point on 99% of them, no bias.
- **Match gate:** a town is extended only if its station values are within 2 points of its own bulletins on at least 95% of at least 30 overlapping days in the archive's last 12 months. Others keep their last bulletin (today: Pune and Pimpri-Chinchwad, whose stations were regrouped, and towns with little overlap).
- **Name differences** are in `station_city_names.csv`. The station file lists both Aurangabads under Bihar; they are split by the board running the monitor (BSPCB or MPCB).
- **Never backwards:** a build whose newest reading is older than the published one fails validation (`build --force` overrides).
- **Alert:** `collect-data` opens one issue when the newest reading is over 30 days old, and closes it when fresh data arrives.

- **Breathing (shown, not scored):** over the 3-year profile, days with AQI above 100 (CPCB "Moderate": discomfort for people with asthma, lung or heart disease) and the share whose named main pollutant was PM10, PM2.5 or ozone, plus the months they cluster in. Bulletin days only (station days carry no pollutant). Under 20 such days: no shares. Pollen: no Indian source; the page says so.

### 4.2 Safety rules
- **Assigning a district:** town → district by point-in-polygon (TopoJSON, STRtree).
- **Rates:** per lakh people, averaged over 2023–2024, using Census 2011 population.
- **Same ground for crimes and people.** NCRB counts crime for today's districts; the population is from 2011. Every district therefore belongs to a unit (`district_units.csv`), and the rate is the unit's crimes over the unit's 2011 population:
  - `own`: not split since 2011.
  - `regrouped`: every district carved from the same 2011 districts, added back together. A new district is linked to each 2011 district that held at least 10% of its area. Towns in one unit share one rate, and the page names the districts.
  - `recount`: Andhra Pradesh's 26 districts use the 2011 population recounted at the 2022 reorganisation. Adding districts back together there would merge most of the state. The 26 figures add up to the state total within 194 people.
  - `state`: Delhi as a whole. The district file holds about 91% of the murders in Delhi's official total, so its rates are labelled minimums.
- **Check:** unit populations must add up to the Census 2011 total within 0.1% (a test).

### 4.3 Healthcare rules (current)
- **Source:** about 56,600 OSM objects tagged `amenity=hospital` or `healthcare=hospital`. Building outlines are reduced to their centre and duplicates removed.
- **Counts:** hospitals within 15 and 30 km of the town centre, the nearest one, and the names of up to 8 nearby.
- **Limits:** this measures OSM mapping density, not care quality. The site says so. Being replaced (§8.1).
- **Safety guard:** the download refuses to save if fewer than 1,000 hospitals come back.

---

## 5. Site

### 5.1 Stack
- **Front end:** static HTML, CSS and vanilla JS with no build step.
- **Map:** MapLibre GL 4.7.1 (jsdelivr) with the OpenFreeMap dark style. All boundary layers are removed.
- **Fallback:** if the style fails (12 s), towns are drawn on a plain background.
- **Hosting:** Cloudflare Workers static assets (`wrangler.jsonc`, `not_found_handling: 404-page`), on the routes retirewhere.in and www.retirewhere.in.

### 5.2 Pages and routes

| Route | What |
|---|---|
| `/` (`#map`) | Map plus ranked list. Panel: profiles, pillar weights, must-haves |
| `#compare/a/b/c` | Side-by-side comparison of up to 3 towns, shareable link |
| `#method` | Methodology: pillars, benchmarks, sources |
| `/town/<id>/` | Static, crawlable town page: scores, "Why consider" and "What to watch out for" (from data), air and temperature charts, nearby hospitals, sources. JSON-LD for the place and breadcrumbs |
| `/state/<id>/` | Towns in a state |
| `/towns/` | All towns A–Z |
| `/sitemap.xml`, `/404.html` | Generated by `pages.py`. Unknown addresses return a real 404 |
| `/robots.txt` | Static |

`#town-x` redirects to `/town/x/`.

### 5.3 Controls
- **Profiles:** Balanced, Clean air & quiet, Healthcare first, Safe & peaceful, Close to an airport, Returning NRI. Each sets the pillar weights.
- **Weights:** 0–4 per live pillar.
- **Must-haves:** maximum average AQI, town size, airport with flights within X km, region (North, South, East, West, Central, North-East).
- **Search** by town name.
- **Persistence:** weights, profile and compare list are kept in localStorage (`rm.*`).

### 5.4 Design
- Dark charcoal with a teal accent (#61c0bf), after retire-map.com, the owner's reference.
- 15 px base type; users zoom for larger text.
- **Desktop:** ranked-list panel beside a full-height map.
- **Phone:** map on top, list below it (never overlapping).
- **Map markers:** ranked towns are coloured by score (amber → slate → teal); unranked towns are hollow circles.
- **Screen readers:** ranking changes are announced through a live region.

### 5.5 Analytics
- **Google Analytics 4:** injected at deploy into every HTML page from the `GA_MEASUREMENT_ID` repo variable, with `send_page_view:false`.
- **Manual events:** `page_view` on route change, plus `town_view`, `weight_change`, `compare_toggle`, `compare_share` and `profile`.
- **Optional:** Umami (`UMAMI_WEBSITE_ID`) and the Cloudflare Web Analytics beacon (`CF_BEACON_TOKEN`).
- **Counting real visitors:** use GA or Cloudflare Web Analytics. The Cloudflare traffic dashboard counts bots.

---

## 6. Pipeline

### 6.1 Steps (`build.py`, mirrored in `graph.py` as a LangGraph StateGraph)
1. **ingest:** read the bulletins (after exclusions and merges) and the source files.
2. **resolve:** CPCB names → towns; uncertain matches go to the review queue.
3. **(human_review):** LangGraph `interrupt()` when run with `--ask`.
4. **compute:** merge all indicators, then score, coverage and live pillars.
5. **validate:** sanity checks, which fail the build.
6. **export:**
   - `site/data/towns.json`: meta (sources, benchmarks, live pillars, air window) plus the towns.
   - The static pages, rebuilt from scratch.
   - The sitemap.

The LangGraph state carries Parquet paths, not DataFrames (needed for checkpointing).

### 6.2 Commands (`python -m retire …`)
| Command | Purpose |
|---|---|
| `fetch-air` | Download the CPCB bulletin archive (~22 MB) and station AQI (~31 MB) |
| `air-age` | Print the age in days of the newest published reading |
| `prepare-safety DIR MAPS` | Map towns to districts, extract NCRB counts and build district units, from checkouts of india-crime-atlas and datameet/maps |
| `fetch-airports` | Refresh the airport list |
| `fetch-climate` | Open-Meteo, resumable, paced, stops on HTTP 429, at most 180 towns per run |
| `fetch-healthcare` | Geofabrik + osmium (falls back to Overpass tiles if osmium is missing) |
| `build [--force]` / `graph [--ask]` | Build the site data. Both exit with an error if validation fails |
| `review` | Print the review queue |

Tests: `cd pipeline && python -m pytest -q`. They cover scoring, coverage gating, the live-pillar threshold, air sources, safety, airports, the healthcare parsers and tile coverage.

### 6.3 CI (GitHub Actions)
- **`deploy.yml` (build-and-deploy):**
  - Triggers: every push to main, Mondays 07:01 IST (refresh AQI and rebuild), or manual.
  - Steps: refresh (Mondays) → test → commit refreshed data and pages → inject analytics → deploy with `cloudflare/wrangler-action@v4`.
  - Secrets: `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID`.
- **`collect-data.yml`:**
  - Triggers: nightly at 02:31 IST, or manual (inputs: climate, healthcare).
  - Steps: fetch-air → hospitals (on the 1st, or if missing) → climate (resumable) → rebuild → commit `pipeline/data/derived/` (always, even if the rebuild fails) → start deploy only if something was committed → stale-air alert.
  - `meta.generated` and the sitemap `lastmod` are the date the data last changed, so a night with nothing new produces no commit and no deploy.
- **Derived data committed to the repo:** `pipeline/data/derived/healthcare.json`, `climate.json`. Raw downloads are not committed.

---

## 7. Known issues (Dec 2026)

1. **Both air sources are updated by hand.** The bulletin archive went from 8 January to 1 November 2026 without an update. Station AQI (§4.1) now covers the gap, currently to 2026-11-30, but it is also irregular. CPCB's old bulletin-PDF addresses now redirect to its homepage, so PDFs are not a fallback; the data.gov.in real-time API (needs a key, has no history) is the remaining option.
2. **`townPage()` in `app.js` and its helpers are unused** since town pages became static. Safe to delete.
3. **Crowding uses city population**, not density. It's an interim proxy, labelled "interim" on the site.
4. **Distances are straight lines**, not road distances. Labelled on the site.
5. **Safety uses Census 2011 population** for 2023–24 crime, which inflates rates where population grew. A district-level reality: no newer official base exists.

---

## 8. Planned work (agreed strategy, not yet built)

### 8.1 Healthcare quality: replace the count with levels of care

| Level | Meaning for a retiree | Source |
|---|---|---|
| 1. Teaching hospital / AIIMS | Heart attack, stroke and cancer can be treated locally | NMC MBBS seat matrix (PDF, ~823 colleges with town; includes AIIMS and JIPMER) |
| 2. NABH-accredited | Independently audited quality | NABH certificate PDFs on portal.nabh.co (address, sanctioned beds, specialty scope, valid-until date) |
| 3. Cashless scheme hospitals | Usable by pensioners | CGHS empanelled hospitals and wellness centres (data.gov.in); PM-JAY counts by district |
| 4. Any hospital | Basic access | OSM (current) |

**New indicators**

| Indicator | Weight | Best → worst |
|---|---|---|
| `tertiary_km`: distance to the nearest medical college or AIIMS | highest | e.g. 5 → 100 km |
| `nabh_30km`: NABH-accredited hospitals within 30 km | | |
| `nabh_100bed_30km`: of those, ones with 100+ beds | | |
| OSM `hospitals_30km` | low | |

**Shown on town pages but not scored at first**
- Specialty coverage within 30 km: cardiology, oncology, nephrology/dialysis, neurology (from NABH scope).
- CGHS city badge and the number of CGHS-empanelled hospitals.
- PM-JAY hospital count for the district.

**Locating hospitals on the map**
- First, match the list's name and city to an OSM hospital in the same town.
- Otherwise, use the town centre.
- Uncertain matches go to the review queue.

**Refresh:** monthly. Drop NABH certificates past their valid-until date.

**Open decision:** whether to collect NABH certificates (public pages, slow polite crawl) or use only the CGHS lists' NABH flag (~1,337 facilities, about a third of NABH hospitals).

**Effort:** about 2 days.

### 8.2 Cost of living: a transparent estimate with a range
No official town-level cost data exists for most of the 281 towns. Build a labelled model:

**Monthly budget (retired couple) = everyday spending + housing + retiree extras**

1. **Everyday spending:** MoSPI HCES 2023-24, urban monthly spending per person by state (all-India urban ₹6,996), using an upper-middle spending band for a "comfortable" budget, × 2 people.
   - v2: district or NSS-region figures from the unit-level data. Needs the owner to register on the MoSPI microdata portal.
2. **Housing:**
   - Modes: "own home" (maintenance only) or "rent a 2BHK".
   - Rent tier: the government HRA city class (X/Y/Z).
   - Rent bands: calibrated from about 30 hand-collected listing samples, marked approximate.
   - NHB RESIDEX: used only to order the 50 cities it covers (it is an index, not price levels).
3. **Retiree extras:** domestic help (state minimum wage for domestic workers), electricity for 200 units/month (state tariff), health insurance for a couple aged 60–70.
   - Each is a one-off collection of ~30 state figures, stored in `data/manual/`.

**Output:** a range, e.g. "₹38k–52k own / +₹14–20k renting". Each line has a source and a confidence label:
- **high:** RESIDEX city with rent samples
- **medium:** HRA-class city
- **low:** state averages only

**Calculator:** users edit any line (their rent, domestic help), and the ranking updates. Saved in localStorage.

**Scoring:** the cost pillar goes live on `budget_mid` once 90% of towns have an estimate.

**Known weakness:** in v1, towns in the same state differ only by housing tier and town size. Say so on the method page.

**Open decisions:** default household (couple/single, own/rent); whether domestic help is in the base budget.

**Effort:** about 2–3 days for v1.

---

## 9. Backlog (not yet agreed)
- **"Near my children":** pick a city and see straight-line or drive distance, nearest airport and direct trains. Client-side.
- **Seasonal mode:** a month slider over the monthly AQI and temperature already in `towns.json`.
- **Shortlist** up to 5 towns, with a shareable link and PDF.
- **Water stress:** CGWB 2025 groundwater stage of extraction per block, shown as a flag.
- **Hazards:** IMD climate hazard atlas (district level: flood, cyclone, heatwave) plus BIS seismic zone, shown as warnings.
- **Senior living communities:** a hand-curated map layer (about 100 projects).
- **Rail access:** distance to a major junction. The DataMeet stations data is already available.
- **Modelled air** (Open-Meteo/CAMS) for towns without a monitor (hill stations, Goa), clearly labelled as modelled.
- **Crowding:** replace population with WorldPop/GHSL density.
- **SEO content:** "best towns under ₹X", "cleanest air in South India"; submit the sitemap to Search Console.
- **LangGraph:** grounded town summaries with a critic node (text only, never numbers).

---

## 10. Change log
- **2026-12-27:** "Breathing and allergies" section on town pages (main pollutant on poor-air days; pollen gap stated).
- **2026-12-19 (safety):** crimes and population now cover the same area. Before, a district split after 2011 had its smaller area's crimes divided by the undivided population, which understated its rate, and the 15 towns in newly formed districts had no rate. All 281 towns now have one.
- **2026-12-19 (air and site fixes, issues #1–#4):**
  - Air extended from 2026-10-25 to 2026-11-30 with station AQI; match gate, no-backwards check and stale-air alert.
  - No nightly commit or deploy when the data has not changed. The Monday refresh now commits the pages too, and a failed refresh is reported.
  - Homepage, state pages, method page, README and the healthcare source brought up to date.
  - Fixed: page views were not recorded on state and "All towns" pages; towns with unknown population passed the town-size filter; blank cells were highlighted as best in Compare; unknown addresses returned the homepage with status 200; Kohima and Puducherry had no state.
- **2026-12-19:** spec created; consolidates all decisions to date. CLAUDE.md and issues #1–#10 added for new sessions.
- **2026-12-09:** healthcare live (Geofabrik + osmium, 56,644 hospitals); climate live (281/281).
- **2026-12-07:**
  - Live-pillar threshold raised 50% → 90%.
  - Town shortlist: 41 stuck names resolved, the 6-month air rule, industrial monitors excluded.
  - Analytics on every page.
- **2026-12-06:** fixed benchmarks; coverage gating (no ranking on missing data); crawlable town and state pages.
- **Earlier:** air, safety, crowding, airport pillars; map-first UX; retirewhere.in on Cloudflare.
