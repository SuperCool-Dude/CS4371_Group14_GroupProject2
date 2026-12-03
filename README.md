# CS4371_Group14_GroupProject2

# Seattle: Member 1

## Project Overview
This portion of the project processes Seattle's historical reported incident data and combines it with temperature data to support an LLM-assisted travel planning application.

## Responsibilities

- Task 1: Incident Data Pipeline with Spark
- Task 2: Monthly Neighbourhood Outlook
- Task 6: Best Month to Visit

## Source Files

| File | Description |
|---|---|
| `config.py` | Shared configuration, API endpoints and file paths |
| `t1_ingest.py` | Downloads and caches Seattle incident data |
| `t1_process.py` | Cleans, classifies and aggregates incident data using PySpark |
| `t2_outlook.py` | Calculates monthly neighbourhood statistics and generates LLM summaries |
| `t6_best_months.py` | Ranks months using temperature and reported incident data |
| `requirements.txt` | Required Python packages |
| `.env.example` | Environment variable template |

## System Requirements

- Python 3.11
- Java 17
- PySpark 3.5
- pandas
- PyArrow
- requests
- python-dotenv

## Installation

Open Command Prompt in the project directory.

Create a virtual environment:

```cmd
py -3.11 -m venv .venv311
```

Activate the environment:

```cmd
.venv311\Scripts\activate.bat
```

Install dependencies:

```cmd
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

Verify Java:

```cmd
java -version
```

Java 17 should be used for compatibility with PySpark 3.5.

## API Configuration

Create a free Socrata app token through the Seattle Open Data portal:

https://data.seattle.gov/

Create a `.env` file in the project root containing:

```env
SOCRATA_APP_TOKEN=your_token_here
```

The actual token must not be committed to GitHub or included in the submission ZIP.

Place `city_temperature.csv` from Homework 2 or Homework 4 inside the `data/` directory.

## Running the Project

### Task 1: Download Incident Data

```cmd
python t1_ingest.py
```

Downloads Seattle incident reports for January 1, 2022, through December 31, 2024, using API pagination and cached responses.

### Task 1: Process Incident Data

```cmd
python t1_process.py
```

Uses PySpark to remove duplicates, invalid dates, missing neighbourhoods, invalid coordinates and incidents outside Seattle city limits.

The records are classified into three categories:

- Persons
- Property
- Other

The processed data is aggregated by neighbourhood, year and month.

### Task 2: Monthly Neighbourhood Outlook

```cmd
python t2_outlook.py July December
```

Calculates the average monthly reported incidents, share of citywide incidents and seasonal ratios for each neighbourhood.

Produces three ranked groups:

- Five neighbourhoods with the most reported incidents
- Five neighbourhoods with the largest seasonal increase
- Five neighbourhoods with the fewest reported incidents

The LLM summary requires Member 3's shared `llm.py` module. Summaries are only displayed when the number validation check passes. Otherwise, the statistical tables remain available.

### Task 6: Best Month to Visit

```cmd
python t6_best_months.py
```

Combines average monthly temperatures from 2020–2024 with average monthly reported incidents from 2022–2024.

The scoring rule uses equal weights:

Score = 0.5 × Normalized Temperature Penalty + 0.5 × Normalized Incident Penalty

The temperature penalty measures the distance from 70°F. Lower scores indicate better rankings under the selected scoring rule.

The three months with the lowest scores are recommended.

## Data Sources

| Source | Purpose |
|---|---|
| Seattle Open Data | Historical reported incidents |
| Washington State Department of Transportation | Seattle municipal boundaries |
| Homework 2/4 temperature dataset | Historical temperature measurements |

Seattle incident API:

https://data.seattle.gov/resource/tazs-3rd5.json

API responses are cached with retrieval timestamps.

## Task 1 Results

| Metric | Result |
|---|---:|
| Raw records | 253,651 |
| Missing neighbourhoods removed | 1,980 |
| Invalid coordinates removed | 34,447 |
| Records outside Seattle removed | 375 |
| Final cleaned records | 216,849 |
| Neighbourhoods | 59 |
| Monthly aggregated rows | 2,124 |

The unit of analysis is a unique offence ID within a report.

## Generated Outputs

All final output files are stored in the `outputs/` directory.

- `neighbourhood_month.parquet`
- `t1_summary.txt`
- `t2_outlook_july.csv`
- `t2_summary_july.md`
- `t2_outlook_december.csv`
- `t2_summary_december.md`
- `t6_best_months.csv`

## Integration with Other Members

The following functions are available for integration with the group application.

Monthly outlook:

```python
from t2_outlook import get_outlook

result = get_outlook("July")
```

Monthly outlook without an LLM call:

```python
result = get_outlook("July", include_summary=False)
```

Best months:

```python
from t6_best_months import best_months

recommendations = best_months().head(3)
```

The `neighbourhood_month.parquet` file is shared with Members 2, 3 and 4.

# Seattle: Member 2 (Hotels & Geo)

## Things Members 3 and 4 Should Know

**Member 3 (LLM & Evaluation)**

- `t8_places.py` (like `t2_outlook.py`) imports `from llm import call_llm, number_check` and assumes:
  - `call_llm(system: str, user: str) -> str`
  - `number_check(summary: str, source_rows: str) -> bool`, where `source_rows` is the exact text sent to the model.

  If your signatures differ, tell Members 1 and 2. Both files call these functions in a single adapter function, so a change is quick.
- Until `llm.py` exists, `outputs/t8_summary_<month>.md` contains a template summary built from the table. Once `llm.py` is in place, rerun `python t8_places.py July December` to get LLM summaries.
- The Task 8 system prompt (`SUMMARY_SYSTEM` in `t8_places.py`) requires "average reported incidents" wording and bans safe/unsafe/dangerous labels. This is useful for the Responsible Use section and the Task 7 evaluation.
- Hotel prices come from Xotelo (TripAdvisor data, free, no key). Its terms of use and caching behaviour belong in the Responsible Use section.

**Member 4 (App & Integration)**

- `cache.py` (`cached_get()`) was written by Member 2 so Tasks 4 and 8 could run. You own it. Keep the signature and return keys (`data`, `retrieved_at`, `from_cache`, `stale`, `error`), because `geo.py`, `t4_hotels.py` and `t8_places.py` depend on them.
- `search_hotels()` returns a dict, not a DataFrame. Show `res["warnings"]` to the user on screen; these are the API-failure and cached-age messages Task 4 requires.
- Each hotel row has `price_source` (`live`, `cached`, `cached (API failed)`, `cached, other dates (API failed)` or `saved snapshot (API failed)`), plus `retrieved_at`, `price_age` and `price_dates`. Use these for the "live/cached + age" display.
- `search_hotels(live=False)` reuses cached prices, which is fast and good for `st.cache_data`. `live=True` fetches fresh prices; use it with `limit=20` for the live demo. A live 20-hotel search took about 2 minutes in testing, so show a spinner. In the demo, consider running the live search once and then reusing the cache.
- `nearby(hotel_id)` uses the most recent `search_hotels()` result in the same process. Otherwise it reads `outputs/t4_hotels.csv`. Pass `hotels=df` explicitly if Streamlit reruns lose module state.
- `best_places(month, budget)` returns `hotels` (with `lat`/`lon`) and `attractions` (with `lat`/`lon`) for the map page, plus `top_10_attractions`, `top_5_neighbourhoods`, `summary` or `fallback_summary`, `warnings` and `sources`. Show `sources` on screen and credit "© OpenStreetMap contributors".
- A check-in date must be in the future and within 345 days. Otherwise `search_hotels()` raises `ValueError`; catch it and ask the user for a follow-up date.
- The `cache/` folder is gitignored. It is about 1.5 MB for Member 2's data, so it can go in the ZIP (assignment limit: 200 MB).

## Responsibilities

- Task 4: Hotel search
- Task 8: Places and neighbourhoods
- Shared `geo.py` (ray-casting point-in-polygon, haversine)

## Source Files

| File | Description |
|---|---|
| `geo.py` | `point_in_polygon()`, `haversine()`, `neighbourhood_of()`, `in_city()`; downloads SPD MCPP neighbourhood polygons |
| `cache.py` | Shared `cached_get()`: saves every response with its retrieval time, reuses it, waits ~1 s before live calls, returns the older copy if a live call fails (Member 4 owns it and may extend it) |
| `t4_hotels.py` | `search_hotels(...)`, `nearby(hotel_id)` |
| `t8_places.py` | `best_places(month, budget)` |

No API keys are needed for Member 2's sources, and no new packages beyond `requirements.txt`.

## Data Sources

| Source | Purpose | Terms |
|---|---|---|
| Xotelo API (`data.xotelo.com`), built on TripAdvisor data | Hotel list with coordinates; nightly price from every booking site | Free and keyless; we cache every response and wait 1 s between calls |
| OpenStreetMap via the Overpass API | Museums, galleries, viewpoints, zoos, aquariums, theme parks, attractions, named parks | ODbL; credit "© OpenStreetMap contributors"; one cached query (with mirror fallback) |
| SPD Micro-Community Policing Plan polygons (ArcGIS) | Neighbourhood polygons whose names match the incident data | City of Seattle open data |

## Running

```cmd
python geo.py                                  :: download neighbourhoods + self-checks
python t4_hotels.py --check-in 2027-07-15 --nights 2 --guests 2 --budget 250
python t4_hotels.py --demo                     :: live search of about 20 hotels (writes no files)
python t8_places.py July December --budget 250
```

Add `--live` to re-fetch prices instead of reusing the cache.

## Task 4: how it works

- The hotel list comes from TripAdvisor location `g60878`. We keep hotels with coordinates inside the city limits (ray-casting) and assign each one an MCPP neighbourhood.
- Check-in must be in the future and within 345 days (about 11 months).
- For each hotel we store the price from every site (`prices_by_site`), the cheapest site, the nightly price, the stay total (cheapest nightly price × nights), the price source (live or cached) and the retrieval timestamp and age.
- `cheapest_in_budget` and `cheapest_in_budget_outside_top5` use Task 2's top-5 most-reported neighbourhoods for the check-in month.
- `nearby(hotel_id)` returns every hotel within 2 km, cheapest first, with its distance and neighbourhood.
- **API failure:** the user gets a warning. The newest cached price for the same stay is shown as `cached (API failed)` with its age. If no copy of that stay is cached, the hotel's prices for other dates are shown as `cached, other dates (API failed)` with those dates. If the hotel list itself is unavailable, the last saved search (`outputs/t4_hotels.csv`) is used.

Results (check-in 2027-07-15, 2 nights, 2 guests, $250/night): 60 hotels, 53 priced. Cheapest within budget: Travelodge by the Space Needle (SLU/CASCADE), $179/night on Agoda.com. Cheapest outside the top 5: Staypineapple Watertown (UNIVERSITY), $198/night on Vio.com. See `outputs/t4_results.txt`.

## Task 8: scoring rules

Attraction score = 0.40·notable + 0.20·visitor_type + 0.25·hotel_access + 0.15·lower_incidents

- **notable:** 1 if the place has a Wikipedia article, 0.5 if it has only a Wikidata item, otherwise 0.
- **visitor_type:** 1 for museums, galleries, zoos, aquariums, theme parks and attractions; 0.75 for viewpoints; 0.25 for parks.
- **hotel_access:** min(hotels within 1 km in budget, 5) / 5.
- **lower_incidents:** 1 − the percentile rank of the neighbourhood's average reported incidents for the month.

Neighbourhood score = 0.30·attractions + 0.30·hotels_in_budget + 0.25·lower_incidents + 0.15·affordability

- **attractions:** min-max of the sum of (notable + visitor_type) over the neighbourhood's attractions.
- **affordability:** 1 − min-max of the median nightly price.

The full justification is in the `t8_places.py` docstring. The LLM summary uses Member 3's `call_llm` / `number_check`, with one retry. If the module is missing, or the summary fails the check, a template summary built only from the table is shown instead.

## Integration

```python
from t4_hotels import search_hotels, nearby
res = search_hotels("2027-07-15", nights=2, guests=2, max_price_per_night=250, live=False)
res["hotels"], res["cheapest_in_budget"], res["warnings"]
nearby(res["cheapest_in_budget"]["hotel_id"])          # within 2 km, cheapest first

from t8_places import best_places
r = best_places("July", 250)
r["top_10_attractions"], r["top_5_neighbourhoods"], r["hotels"], r["summary"] or r["fallback_summary"], r["sources"]
```

## Windows Compatibility

A Hadoop NativeIO compatibility error occurred when writing the final Parquet output on Windows.

To resolve this issue, the final aggregated Spark DataFrame is converted to pandas and exported using PyArrow. All cleaning, classification and aggregation operations remain implemented in PySpark.

## Limitations and Responsible Use

- Reported incidents do not directly measure individual visitor risk.
- Incident counts may be affected by reporting practices and missing location information.
- The other category includes records classified by Seattle as not a crime.
- Demographic fields are not used.
- Historical averages do not guarantee future conditions.
- LLM-generated summaries require validation against the supplied data.

## Submission Notes

The full raw incident dataset, virtual environment and private API token must not be included in the final submission.

API caches should be handled according to the assignment's submission requirements.

AI assistance used during development and debugging must be documented in the report's AI use appendix, with complete chat transcripts included in the `ai_transcripts/` directory.

# Seattle: Member 3 (LLM & Evaluation)

## Files

| File | Purpose |
| --- | --- |
| `llm.py` | Shared LLM module: `call_llm`, `validate_json`, `number_check`, disk cache, retries, optional OpenRouter backup, `stats` |
| `t3_llm_vs_data.py` | Task 3: asks two LLMs to rank Seattle neighbourhoods by reported incidents with and without data, and scores them against the real data |
| `t7_testset.json` | Task 7: 27 hand-labelled requests with expected behaviour and fields |
| `t7_evaluate.py` | Task 7: runs the requests through the app and scores them |
| `t7_app_adapter.py` | Task 7: lets the scorer call the real `app.py` without the Streamlit screen |
| `test_llm.py`, `test_t3.py`, `test_t7.py` | Offline tests (no keys, no network) |

## LLM keys

Copy `.env.example` to `.env` and fill in your own keys. `.env` is ignored by git; never commit a key.

| Variable | Use |
| --- | --- |
| `GROQ_API_KEY` | Main LLM (`openai/gpt-oss-120b`), free tier |
| `GEMINI_API_KEY`, `GEMINI_MODEL` | Second model for Task 3 |
| `OPENROUTER_API_KEY` | Optional backup only; leave empty if unused |

## Running

Offline tests (no keys needed):

    python test_llm.py
    python test_t3.py
    python test_t7.py

Task 3 (live calls, results cached; writes `outputs/t3_*`):

    python t3_llm_vs_data.py --second gemini

Task 7 (live calls; writes `outputs/t7_evaluation.csv` and `outputs/t7_summary.txt`):

    python t7_evaluate.py --app t7_app_adapter:handle_message --no-llm-cache

## Notes

- Every call is one HTTPS request at temperature 0, cached on disk, with at least 1 second between live calls and up to 3 attempts on 429, 5xx or an empty answer.
- `number_check` blocks any summary containing a number that is not in the data sent to the model.
- Task 7 labels were fixed before the first run and were not changed afterwards.
- Hotel searches in the app can take 3 minutes when prices are fetched live; use the cache for demos.
