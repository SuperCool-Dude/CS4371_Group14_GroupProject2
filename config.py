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


def make_dirs():
    for path in (DATA, CACHE, OUTPUTS):
        path.mkdir(parents=True, exist_ok=True)
