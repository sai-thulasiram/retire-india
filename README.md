# RetireWhere ([retirewhere.in](https://retirewhere.in))

An interactive map that ranks Indian towns for retirement on measured data, with user-set priorities and a source and date behind every number.

**Spec:** product, data sources, scoring rules, known issues and roadmap are in [SPEC.md](SPEC.md). This README covers only running and deploying. Data licences are in [DATA_LICENSES.md](DATA_LICENSES.md).

## Run the pipeline

```bash
cd pipeline
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python -m retire fetch-air          # ~54 MB from GitHub: bulletin archive + station AQI
python -m retire build              # or: python -m retire graph   (LangGraph)

# Safety (only after adding towns): needs a checkout of the district data
git clone --depth 1 https://github.com/hahaharshil/india-crime-atlas /tmp/atlas
git clone --depth 1 https://github.com/datameet/maps /tmp/maps     # 2011 district boundaries
python -m retire prepare-safety /tmp/atlas /tmp/maps && python -m retire build
python -m retire review             # towns needing a human decision
python -m pytest -q

# Slow downloads: normally left to the collect-data workflow
python -m retire fetch-climate      # Open-Meteo, resumable, paced under the free limits
python -m retire fetch-healthcare   # Geofabrik India extract; needs osmium-tool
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

- `deploy.yml`: tests and deploys on every push to `main`; Mondays it refreshes AQI first and commits the result. Finishes in a few minutes.
- `collect-data.yml`: nightly, the slow downloads. Climate (Open-Meteo, resumable and paced under the free limits) and hospitals (all of India from OpenStreetMap in one request, refreshed on the 1st). Commits and starts a deploy only if the data changed, and opens an issue when air data is over 30 days old. Run it by hand from Actions → collect-data → Run workflow.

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
