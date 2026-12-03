"""Shared paths and Seattle-specific settings."""
from pathlib import Path
import os
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / '.env')
CITY = 'Seattle'
INCIDENT_URL = 'https://data.seattle.gov/resource/tazs-3rd5.json'
CITY_LIMITS_URL = (
    "https://data.wsdot.wa.gov/arcgis/rest/services/"
    "Shared/PoliAdminBndryData/FeatureServer/1/query"
)
START = '2022-01-01T00:00:00'
END = '2025-01-01T00:00:00'  # exclusive
YEARS = [2022, 2023, 2024]
MONTHS = list(range(1, 13))
PAGE_SIZE = 5000
DATA = ROOT / 'data'
CACHE = ROOT / 'cache' / 'seattle_member1'
OUTPUTS = ROOT / 'outputs'
RAW = DATA / 'raw_incidents.parquet'
BOUNDARY = DATA / 'seattle_city_limits.geojson'
TEMPERATURE = DATA / 'city_temperature.csv'
MONTHLY = OUTPUTS / 'neighbourhood_month.parquet'
TOKEN = os.getenv('SOCRATA_APP_TOKEN', '')
FIELDS = ['report_number', 'offense_id', 'offense_date', 'report_date_time',
          'neighborhood', 'nibrs_crime_against_category', 'offense_sub_category',
          'latitude', 'longitude']
COUNTS = ['total_incidents', 'persons_count', 'property_count', 'other_count']

# ---- Role 2: hotels, geo and places (Tasks 4 and 8) ----
# SPD Micro-Community Policing Plan polygons: the same neighbourhood names used
# in the incident data, so ray-casting results join directly to Task 1/2 output.
NEIGHBOURHOOD_URL = ('https://services.arcgis.com/ZOyb2t4B0UYuYNYH/arcgis/rest/services/'
                     'MCPP/FeatureServer/0/query')
NEIGHBOURHOODS = DATA / 'seattle_mcpp_neighbourhoods.geojson'
# Xotelo: free, keyless TripAdvisor-based price API (one rate per booking site).
XOTELO_LIST_URL = 'https://data.xotelo.com/api/list'
XOTELO_RATES_URL = 'https://data.xotelo.com/api/rates'
TRIPADVISOR_LOCATION = 'g60878'  # Seattle, Washington
HOTEL_LIMIT = 60          # Task 4 needs 50+; fetch a margin for hotels without coordinates
DEMO_HOTEL_LIMIT = 20     # smaller live search for the demo
MAX_DAYS_AHEAD = 345      # "about 11 months" of future check-in dates
OVERPASS_URLS = ['https://overpass-api.de/api/interpreter',
                 'https://overpass.private.coffee/api/interpreter',
                 'https://maps.mail.ru/osm/tools/overpass/api/interpreter']
SEATTLE_BBOX = (47.48, -122.46, 47.74, -122.22)  # south, west, north, east
CACHE_ROLE2 = ROOT / 'cache' / 'role2'
HOTEL_SNAPSHOT = OUTPUTS / 't4_hotels.csv'  # last good search: backup when the API fails


def make_dirs():
    for path in (DATA, CACHE, OUTPUTS, CACHE_ROLE2):
        path.mkdir(parents=True, exist_ok=True)
