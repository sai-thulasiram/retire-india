"""Paths, source URLs and scoring weights. Everything tunable lives here."""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
RAW = DATA / "raw"
MANUAL = DATA / "manual"
PROCESSED = DATA / "processed"
SITE_DATA = ROOT.parent / "site" / "data"

# --- Sources -----------------------------------------------------------------
AQI_BULLETINS_URL = (
    "https://raw.githubusercontent.com/urbanemissions-info/AQI_bulletins/main/"
    "data/Processed/AllIndiaBulletinsMaster2026_openrefined.csv"
)
AQI_BULLETINS_FILE = RAW / "aqi_bulletins.csv"
# Second source for the days after the bulletin archive ends (it is updated by hand, months apart).
AQI_STATIONS_URL = "https://raw.githubusercontent.com/Vonter/india-cpcb-aqi/main/data/cpcb-aqi.parquet"
AQI_STATIONS_FILE = RAW / "cpcb_station_aqi.parquet"
STATION_NAMES_FILE = MANUAL / "station_city_names.csv"   # station-file city -> bulletin city, where they differ
CITY_STATE_FILE = MANUAL / "cpcb_city_state.csv"      # CPCB city -> state (ODbL, Vonter/india-cpcb-aqi)
TOWN_OVERRIDES_FILE = MANUAL / "town_overrides.csv"   # human-approved fixes (HITL output)
REVIEW_QUEUE_FILE = PROCESSED / "review_queue.csv"    # low-confidence matches waiting for a human
COST_INPUTS_FILE = MANUAL / "cost_inputs.csv"
CLIMATE_DIR = RAW / "climate"
HEALTH_DIR = RAW / "healthcare"

OPEN_METEO_ARCHIVE = "https://archive-api.open-meteo.com/v1/archive"
OVERPASS_URL = "https://overpass-api.de/api/interpreter"

SOURCES = {
    "air": {
        "name": "CPCB daily AQI bulletins, compiled by UrbanEmissions.info",
        "url": "https://github.com/urbanemissions-info/AQI_bulletins",
        "licence": "GODL-India (data), GPL-3.0 (parser)",
    },
    "air_recent": {
        "name": "CPCB 4 pm station AQI averaged by city, for days after the bulletin archive ends, compiled by Vonter/india-cpcb-aqi",
        "url": "https://github.com/Vonter/india-cpcb-aqi",
        "licence": "ODbL 1.0",
    },
    "geo": {
        "name": "GeoNames cities (population >= 15,000) via geonamescache",
        "url": "https://www.geonames.org/",
        "licence": "CC BY 4.0",
    },
    "state": {
        "name": "CPCB station list, compiled by Vonter/india-cpcb-aqi",
        "url": "https://github.com/Vonter/india-cpcb-aqi",
        "licence": "ODbL 1.0",
    },
    "safety": {
        "name": "NCRB Crime in India, district tables 2023-2024 (via Esri India Living Atlas), Census 2011 population",
        "url": "https://ncrb.gov.in/crime-in-india.html",
        "licence": "Government of India data; compiled by github.com/hahaharshil/india-crime-atlas",
    },
    "airport": {
        "name": "OurAirports: Indian airports with scheduled flights",
        "url": "https://ourairports.com/countries/IN/",
        "licence": "Public domain",
    },
    "climate": {
        "name": "Open-Meteo historical weather API, daily data 2024-2025",
        "url": "https://open-meteo.com/",
        "licence": "CC BY 4.0",
    },
    "healthcare": {
        "name": "OpenStreetMap hospitals (Geofabrik India extract)",
        "url": "https://www.openstreetmap.org/",
        "licence": "ODbL 1.0",
    },
}

# --- Air pillar ----------------------------------------------------------------
AIR_WINDOW_DAYS = 365          # indicators use a town's latest 12 months of readings
AIR_PROFILE_YEARS = 3          # monthly profile averages the 3 years up to the town's last reading
AIR_MIN_DAYS = 180             # at least 6 months of readings in that 12-month window, or no air score
AIR_STALE_DAYS = 60            # window ending this long before the newest bulletin -> flagged "older readings"
AIR_MAX_AGE_YEARS = 4          # ignore windows that ended more than 4 years before the newest bulletin
EXCLUDED_MONITORS_FILE = MANUAL / "excluded_monitors.csv"   # industrial sites, city neighbourhoods
MONITOR_MERGES_FILE = MANUAL / "monitor_merges.csv"         # several monitors -> one town
AIR_ALERT_DAYS = 30            # collect-data opens a GitHub issue when the newest reading is older than this
# A town is extended with station readings only if they reproduce its own bulletins where both exist.
AIR_MATCH_TOLERANCE = 2        # AQI points
AIR_MATCH_SHARE = 0.95         # share of overlapping days within the tolerance
AIR_MATCH_MIN_DAYS = 30        # overlapping days needed in the archive's last 12 months
# Breathing section: what drives the days at "Moderate" or worse, over the 3-year profile. Shown, not scored.
AIR_SENSITIVE_THRESHOLD = 100  # CPCB: from 101, breathing discomfort for people with lung disease, asthma or heart disease
AIR_DRIVER_MIN_DAYS = 20       # fewer such days than this: say so instead of showing shares
AIR_BAD_THRESHOLD = 200        # AQI > 200 = "Poor" or worse on the CPCB scale

# --- Pillar indicators ---------------------------------------------------------
# (column, direction, weight, benchmark)
# direction: -1 = lower is better, +1 = higher is better
# benchmark: (best, worst) values on a fixed scale -> score 100 at best, 0 at worst, linear between.
#   Fixed benchmarks keep a town's score stable when other towns are added.
#   None = no recognised standard exists, so the indicator is ranked against the other towns (percentile).
INDICATORS = {
    "air": [
        ("mean_aqi", -1, 0.5, (30, 200)),          # CPCB scale: <=50 good, 101-200 moderate
        ("bad_days", -1, 0.3, (0, 120)),           # days/yr above AQI 200 ("Poor" or worse)
        ("worst_month_aqi", -1, 0.2, (50, 300)),
    ],
    "safety": [                                    # no national benchmark for district crime rates
        ("violent_rate", -1, 0.6, None),
        ("property_rate", -1, 0.4, None),
    ],
    "crowding": [
        ("log_population", -1, 1.0, (5.0, 6.7)),   # 1 lakh people -> 100, 50 lakh -> 0 (log10 scale)
    ],
    "healthcare": [
        ("hospitals_15km", +1, 0.4, (30, 0)),
        ("hospitals_30km", +1, 0.3, (60, 0)),
        ("hospital_nearest_km", -1, 0.3, (2, 30)),
    ],
    "airport": [
        ("airport_km", -1, 0.7, (20, 200)),        # nearest airport with scheduled flights, straight line
        ("major_airport_km", -1, 0.3, (50, 400)),
    ],
    "climate": [
        ("hot_days", -1, 0.4, (0, 90)),            # days/yr at 38 C or hotter
        ("heat_stress_days", -1, 0.4, (0, 120)),   # days/yr feeling like 40 C or more
        ("cold_nights", -1, 0.2, (5, 90)),         # nights/yr at 8 C or colder
    ],
    "cost": [
        ("budget_mid", -1, 1.0, (25000, 150000)),  # monthly INR for a retired couple
    ],
}

# A pillar counts as "live" once at least this share of towns has it. Only towns with every
# live pillar are ranked; the rest are listed separately as incomplete (never ranked on less evidence).
LIVE_PILLAR_SHARE = 0.9  # a pillar counts in rankings once 90% of towns have it, so a half-finished collection never unranks towns

PILLARS = ["air", "safety", "healthcare", "airport", "crowding", "cost", "climate"]
