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
        "name": "OpenStreetMap hospitals via Overpass API",
        "url": "https://www.openstreetmap.org/",
        "licence": "ODbL 1.0",
    },
}

# --- Air pillar ----------------------------------------------------------------
AIR_WINDOW_DAYS = 365          # indicators use the latest 12 months in the data
AIR_PROFILE_YEARS = 3          # monthly profile averages the last 3 years
AIR_MIN_DAYS = 200             # fewer reporting days in the window -> no air score
AIR_BAD_THRESHOLD = 200        # AQI > 200 = "Poor" or worse on the CPCB scale

# --- Pillar indicator weights (inside each pillar) -----------------------------
# direction: -1 = lower is better, +1 = higher is better
INDICATORS = {
    "air": [
        ("mean_aqi", -1, 0.5),
        ("bad_days", -1, 0.3),
        ("worst_month_aqi", -1, 0.2),
    ],
    "crowding": [
        ("log_population", -1, 1.0),
    ],
    "safety": [
        ("violent_rate", -1, 0.6),   # murder + rape + kidnapping + robbery per lakh, district
        ("property_rate", -1, 0.4),  # theft + burglary per lakh, district
    ],
    "climate": [
        ("hot_days", -1, 0.4),          # days/yr with max temp >= 38 C
        ("heat_stress_days", -1, 0.4),  # days/yr with feels-like max >= 40 C (humid heat)
        ("cold_nights", -1, 0.2),       # nights/yr with min temp <= 8 C
    ],
    "healthcare": [
        ("hospitals_15km", +1, 0.4),
        ("hospitals_30km", +1, 0.3),
        ("hospital_nearest_km", -1, 0.3),
    ],
    "airport": [
        ("airport_km", -1, 0.7),        # nearest airport with scheduled flights, straight line
        ("major_airport_km", -1, 0.3),  # nearest large (hub) airport
    ],
    "cost": [
        ("budget_mid", -1, 1.0),
    ],
}

PILLARS = ["air", "safety", "healthcare", "airport", "crowding", "cost", "climate"]
