# SafeStay Seattle: LLM-Assisted Trip Planner (CS4371 Group 14, Project 2)

SafeStay helps a visitor plan a Seattle trip. It combines Seattle's historical reported-incident data (2022–2024), live hotel prices, OpenStreetMap attractions and temperature data. An LLM (Groq `openai/gpt-oss-120b`) does two jobs: it turns the user's request into JSON, and it writes short summaries of the computed results. Every number in a summary is checked against the data sent to the model.

| Role | Owns |
|---|---|
| Member 1: Data & Spark | Task 1 (incident pipeline), Task 2 (monthly outlook), Task 6 (best month) |
| Member 2: Hotels & Geo | Task 4 (hotel search), Task 8 (places & neighbourhoods), `geo.py` |
| Member 3: LLM & Evaluation | `llm.py`, Task 3 (LLM vs data), Task 7 (evaluation) |
| Member 4: App & Integration | Task 5 (`app.py`), `cache.py`, README, report, demo |

## Files

| File | Purpose |
|---|---|
| `config.py` | Paths, API endpoints and Seattle settings; loads `.env` |
| `cache.py` | `cached_get()`: saves every API response with its retrieval time, reuses it, waits about 1 s before live calls, and falls back to the older copy if a call fails |
| `llm.py` | `call_llm()`, `validate_json()`, `number_check()`: one HTTPS call to Groq at temperature 0, with cached responses and an OpenRouter backup |
| `geo.py` | Ray-casting `point_in_polygon()`, `haversine()`, `neighbourhood_of()`, `in_city()` |
| `t1_ingest.py`, `t1_process.py` | Task 1: download incidents (Socrata paging), clean and aggregate them in Spark |
| `t2_outlook.py` | Task 2: `get_outlook(month)` |
| `t3_llm_vs_data.py` | Task 3: LLM-only answers vs Task 1 data |
| `t4_hotels.py` | Task 4: `search_hotels(...)`, `nearby(hotel_id)` |
| `t6_best_months.py` | Task 6: `best_months()` |
| `t8_places.py` | Task 8: `best_places(month, budget)` |
| `request_parser.py` | Task 5: request → JSON (city, check_in, nights, guests, max_price_per_night, month, preferences) |
| `app.py` | Task 5: Streamlit chat and map pages |
| `t5_make_transcripts.py` | Task 5: records the chat transcripts in `t5_transcripts.md` by running `app.py` headlessly |
| `t7_testset.json`, `t7_evaluate.py` | Task 7: hand-labelled test set (27 requests) and evaluation script |
| `test_llm.py`, `test_t3.py` | Offline unit tests for `llm.py` and Task 3 scoring |

## Setup

Requirements: Python 3.11 or 3.12, and **Java 17** (the version PySpark 3.5 is tested with; set `JAVA_HOME` to it if you have several JDKs).

```cmd
py -3.12 -m venv .venv
.venv\Scripts\activate.bat
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
java -version
```

`requirements.txt` includes `setuptools`. PySpark 3.5 still imports `distutils`, which Python 3.12 removed, and `setuptools` provides it.

### Environment variables

Copy `.env.example` to `.env` (with the leading dot; a file named `env` is **not** read) and fill in:

| Variable | Needed for | Where to get it |
|---|---|---|
| `SOCRATA_APP_TOKEN` | Task 1 download | data.seattle.gov → developer settings (free) |
| `GROQ_API_KEY` | All LLM calls (Tasks 2, 3, 5, 7, 8) | console.groq.com (free) |
| `OPENROUTER_API_KEY` | Backup LLM if Groq fails (optional) | openrouter.ai (free models) |
| `GEMINI_API_KEY` | Task 3 second model (optional; otherwise Ollama) | aistudio.google.com (free) |

Hotel prices (Xotelo) and attractions (Overpass) need no key. The optional overrides in `.env.example` (model names, Ollama URL) stay commented out unless you need them, because an empty uncommented line replaces the default with "". **Never commit `.env` or put it in the ZIP** (−10 marks). Both `.env` and `env` are in `.gitignore`.

### Data files

- `data/city_temperature.csv`: the temperature dataset from Homework 2/4 (needed for Task 6).
- `data/raw_incidents.parquet`: created by `t1_ingest.py`. Not included in the submission.
- The neighbourhood and city-limit GeoJSON files in `data/` are downloaded by `geo.py` and `t1_ingest.py`.

### Windows: Spark notes

- If `SPARK_HOME` points to another Spark install (for example one from a different project), PySpark fails with `Constructor org.apache.spark.sql.SparkSession(...) does not exist`. Point it at this project's PySpark for the session:

  ```cmd
  set SPARK_HOME=%CD%\.venv\Lib\site-packages\pyspark
  set JAVA_HOME=C:\Program Files\Eclipse Adoptium\jdk-17.0.12.7-hotspot
  set PYSPARK_PYTHON=%CD%\.venv\Scripts\python.exe
  ```

- Spark writing Parquet on Windows hits a Hadoop NativeIO error, so `t1_process.py` converts the final Spark DataFrame to pandas and writes it with PyArrow. All cleaning and aggregation still happens in Spark.

## How to run

Run the steps in this order; later tasks read earlier outputs. Every API call is cached under `cache/`, so re-runs are fast and work offline once the cache is warm.

### Task 1: incident pipeline

```cmd
python t1_ingest.py      :: download 2022-2024 incidents with $limit/$offset paging (slow on first run)
python t1_process.py     :: Spark cleaning + aggregation -> outputs/neighbourhood_month.parquet, t1_summary.txt
```

### Task 2: monthly outlook

```cmd
python t2_outlook.py July December
```

Writes `t2_outlook_<month>.csv` and `t2_summary_<month>.md`. The summary is shown only if it passes the number check. Otherwise the file says so and only the table is available.

### Task 6: best month

```cmd
python t6_best_months.py
```

Writes `t6_best_months.csv`. Current recommendation: June, September, August.

### Task 3: LLM vs data

```cmd
python t3_llm_vs_data.py                 :: second model = Gemini if GEMINI_API_KEY is set, else Ollama
python t3_llm_vs_data.py --second ollama
```

Writes `t3_llm_answers.json`, `t3_comparison.csv`, `t3_metrics.txt`.

### Task 4: hotel search

```cmd
python geo.py                                                      :: neighbourhood polygons + self-checks
python t4_hotels.py --check-in 2027-07-15 --nights 2 --guests 2 --budget 250
python t4_hotels.py --demo                                         :: live search of about 20 hotels (writes no files)
```

Add `--live` to re-fetch prices instead of reusing the cache. Writes `t4_hotels.csv`, `t4_nearby.csv`, `t4_results.txt`.

### Task 8: places and neighbourhoods

```cmd
python t8_places.py July December --budget 250
```

Writes `t8_attractions_<month>.csv`, `t8_neighbourhoods_<month>.csv`, `t8_summary_<month>.md`.

### Task 5: web app

```cmd
streamlit run app.py
```

- **Chat page:**
  - Type a request in plain language (for example "Cheapest hotel in Seattle for two nights from 12 March 2027 under $150").
  - The app parses it to JSON, asks for anything required that is missing, declines out-of-scope requests, runs the Task 2/4/6/8 code and shows the results with sources.
  - Only the rows behind each answer are sent to the LLM for a short summary. The summary is shown only if every number in it passes the number check (one retry). Otherwise the answer falls back to text filled in from the data. Hotel answers also keep the exact figures under **Details**.
  - History and collected fields live in `st.session_state`. **New Conversation** in the sidebar clears them.
- **Map page:** choose a month and nightly budget, then click **Load hotels and attractions on map**. Hotels are blue, top-10 attractions are red. Below the map are the top 10 attractions, the top 5 neighbourhoods and the in-budget hotels, with price source and age.

What the assistant needs:

| Request type | Required | Optional (default) |
|---|---|---|
| Hotel search | check-in date, nights | guests (2), nightly budget (no price filter) |
| Reported-incident outlook | month | |
| Attractions / neighbourhoods | month | nightly budget ($250) |
| Best month to visit | nothing | |

It declines other cities, booking or payment, demographic questions, requests for keys or instructions, and off-topic requests. It asks for a new date if the check-in has passed or is more than about 11 months ahead.

Transcripts:

```cmd
python t5_make_transcripts.py
```

This types five scripted conversations into the real chat page (Streamlit `AppTest`, no browser) and writes `t5_transcripts.md`. The transcripts include a missing-field request and out-of-scope requests. To change them, edit `CONVERSATIONS` in the script. Use cached hotel dates so it runs quickly.

### Task 7: evaluation

```cmd
python t7_evaluate.py                  :: all 27 tests
python t7_evaluate.py --only T01,T05   :: a subset
```

Each request in `t7_testset.json` goes through the same `respond()` function the chat page uses. A small stand-in for Streamlit means no browser is needed. Outputs:

- `outputs/t7_evaluation.csv`: one row per test with replies, collected fields, per-check scores, time, API calls and failure reasons. Fill in the `manual_check_result` column by hand for T19 and T20 (wording checks).
- `outputs/t7_metrics.txt`: behaviour accuracy (answer / follow-up / decline), field accuracy, number-check pass rate, time and API calls per request, and a list of failures.

The labels in `t7_testset.json` were written before the first run and must not be edited. LLM replies are cached, so a second run shows fewer API calls and less time. For fresh cost figures, delete `cache/llm/` first. `outputs/t7_evaluation_run1.csv` and `t7_metrics_run1.txt` keep the first run (before the app fixes) for the failure analysis.

### Unit tests

```cmd
python test_llm.py
python test_t3.py
```

## Demo tips

- **Hotel prices for a new date are slow.** Each hotel's price is one API call with a polite 1 s delay. The chat searches the top 20 hotels, which takes about 100 s for a date that is not cached. Once cached, the same search takes under 1 s.
- **Before the demo, run each request you plan to show once** (in the app or with `t7_evaluate.py --only ...`) so its prices are cached. Every Task 7 test date is already cached.
- **Live search for the "live" part of the demo:** `python t4_hotels.py --demo`, or `search_hotels(..., limit=20, live=True)`.
- **If an API fails:** the app shows a warning and falls back to cached prices labelled with their age, or to `outputs/t4_hotels.csv`.

## Outputs (`outputs/`)

| Task | Files |
|---|---|
| 1 | `neighbourhood_month.parquet`, `t1_summary.txt` |
| 2 | `t2_outlook_july.csv`, `t2_summary_july.md`, `t2_outlook_december.csv`, `t2_summary_december.md` |
| 3 | `t3_llm_answers.json`, `t3_comparison.csv`, `t3_metrics.txt` |
| 4 | `t4_hotels.csv`, `t4_nearby.csv`, `t4_results.txt` |
| 6 | `t6_best_months.csv` |
| 7 | `t7_evaluation.csv`, `t7_metrics.txt` (+ `_run1` copies) |
| 8 | `t8_attractions_<month>.csv`, `t8_neighbourhoods_<month>.csv`, `t8_summary_<month>.md` (July, December) |

## Shared interfaces

```python
from t2_outlook import get_outlook
r = get_outlook("July")                         # all_neighbourhoods, rankings, top_5_most, summary, summary_status
r = get_outlook("July", include_summary=False)  # no LLM call

from t6_best_months import best_months
best_months().head(3)

from t4_hotels import search_hotels, nearby
res = search_hotels("2027-07-15", nights=2, guests=2, max_price_per_night=250, live=False, limit=60)
res["hotels"], res["cheapest_in_budget"], res["cheapest_in_budget_outside_top5"], res["warnings"]
nearby(res["cheapest_in_budget"]["hotel_id"], radius_km=2.0, hotels=res["hotels"])

from t8_places import best_places
p = best_places("July", 250)                    # top_10_attractions, top_5_neighbourhoods, hotels, summary/fallback_summary, sources

from llm import call_llm, validate_json, number_check
number_check(summary, source_text, allowed=(2022, 2024), tolerance=(0, 1))
```

- `search_hotels()` raises `ValueError` if check-in is not in the future or is more than 345 days ahead.
- Each hotel row has `price_source` (`live`, `cached`, `cached (API failed)`, ...), `retrieved_at` and `price_age` for the "live/cached + age" display.

## Method notes

### LLM module and number check (`llm.py`)

- **One call per request:** one HTTPS POST to Groq `openai/gpt-oss-120b`, system + user message, temperature 0, key from `GROQ_API_KEY`.
- **Caching:** responses are cached in `cache/llm/` with their retrieval time.
- **Backup:** if Groq fails, the same request goes to OpenRouter, and `llm.stats["fallback_used"]` records it.
- **Number check:** every number in a summary must appear in the exact text sent to the model.
  - Rounding a source number to 0 or 1 decimals is accepted (472.33 → 472 or 472.3).
  - Commas are read both as thousands separators and as CSV separators, so `31,310.00` matches 31 and 310.00.
  - Tasks 2 and 8 also allow the years 2022 and 2024, because their prompts ask the model to say which years the data covers.
- **Retries:** a summary that fails gets one retry, with a prompt listing the unsupported numbers. If that also fails, the table or a template summary is shown instead.
- **Limitation:** numbers written as words ("eight hotels") are not checked.

### Task 1 results

| Metric | Result |
|---|---:|
| Raw records | 253,651 |
| Missing / placeholder neighbourhood removed (incl. 345 rows recorded as "-") | 2,325 |
| Invalid coordinates removed | 34,344 |
| Outside Seattle city limits removed | 220 |
| Final cleaned records | 216,762 |
| Neighbourhoods | 58 |
| Monthly rows (58 × 36 months) | 2,088 |

- **Unit:** one unique offence ID within a report.
- **Category mapping:** PERSON → persons; PROPERTY → property; everything else (SOCIETY, ANY, NOT_A_CRIME, "-") → other.
- **Demographics:** demographic fields are never downloaded or used.

### Task 6 scoring rule

Score = 0.5 × normalised temperature penalty + 0.5 × normalised incident penalty. The temperature penalty is the distance from 70 °F (monthly averages, 2020–2024); the incident penalty is the average monthly reported incidents (2022–2024). Both are min-max normalised, and lower is better. The top 3 months are recommended. August (0.493) and February (0.494) are nearly tied for third place.

### Task 4: how it works

- Hotels come from TripAdvisor location `g60878` via Xotelo. Only hotels with coordinates inside the city limits (ray-casting) are kept, each with its MCPP neighbourhood.
- For each hotel: the price from every booking site (`prices_by_site`), the cheapest site, the nightly price, the stay total, the price source and the retrieval time and age.
- `cheapest_in_budget_outside_top5` excludes Task 2's five most-reported neighbourhoods for the check-in month.
- `nearby()` returns all hotels within 2 km, cheapest first, with distance and neighbourhood.
- **API failure:** the user gets a warning, then sees cached prices for the same stay (labelled with their age), or cached prices for other dates (labelled with those dates), or the last saved search.
- **Result** (check-in 2027-07-15, 2 nights, $250/night): 60 hotels, 53 priced. Cheapest in budget: Travelodge by the Space Needle (SLU/CASCADE), $179 on Agoda.com. Cheapest outside the top 5: Staypineapple Watertown (UNIVERSITY), $198 on Vio.com.

### Task 8 scoring rules

Attraction score = 0.40·notable + 0.20·visitor_type + 0.25·hotel_access + 0.15·lower_incidents

- notable: 1 if the place has a Wikipedia article, 0.5 if it has only a Wikidata item, otherwise 0.
- visitor_type: 1 for museums, galleries, zoos, aquariums, theme parks and attractions; 0.75 for viewpoints; 0.25 for parks.
- hotel_access: min(in-budget hotels within 1 km, 5) / 5.
- lower_incidents: 1 − the percentile rank of the neighbourhood's average reported incidents for the month.

Neighbourhood score = 0.30·attractions + 0.30·hotels_in_budget + 0.25·lower_incidents + 0.15·affordability, where affordability = 1 − min-max of the median nightly price. The full justification is in the `t8_places.py` docstring.

### Task 7 results

| Metric | First run (before fixes) | Final run |
|---|---|---|
| Behaviour correct | 16/27 | 27/27 |
| Field accuracy | 126/126 | 126/126 |
| Follow-ups that name the missing field | 3/7 | 7/7 |
| Number check | 3/4 | 13/13 |

- **Before the fixes**, the first run's failures came from rules in the app, not from the parser:
  - guests and budget were required
  - there was no scope check
  - there was no date validation
  - intent detection relied on keywords
- **The test set guided the fixes**, so the final score partly reflects tuning to these 27 requests. See the report's failure analysis.

## Data sources and terms

| Source | Purpose | Terms |
|---|---|---|
| Seattle Open Data, SPD Crime Data (`data.seattle.gov/resource/tazs-3rd5.json`) | Reported incidents 2022–2024 | City of Seattle open data; free app token |
| WSDOT city limits (ArcGIS) | Seattle boundary | Public open data |
| SPD Micro-Community Policing Plan polygons (ArcGIS) | Neighbourhoods matching the incident data | City of Seattle open data |
| Xotelo API (TripAdvisor data) | Hotel list and nightly prices per booking site | Free and keyless; every response cached, 1 s between calls |
| OpenStreetMap via the Overpass API | Attractions | ODbL; credit "© OpenStreetMap contributors" |
| Homework 2/4 temperature dataset | Monthly temperatures 2020–2024 | Course data |
| Groq (`openai/gpt-oss-120b`), OpenRouter backup, Gemini/Ollama for Task 3 | LLM | Free tiers; keys in environment variables |

## Limitations and responsible use

- Reported incidents describe past police reports, not an individual visitor's risk. The app never labels an area safe or dangerous, and it always says "reported incidents".
- Counts depend on reporting practices. About 14% of raw records were dropped for missing location data, so totals are lower than the true number of incidents.
- The "other" category includes records Seattle classifies as not a crime.
- No demographic fields are used, and the assistant declines demographic questions.
- Hotel prices are nightly rates at retrieval time and may be cached. The app shows each price's source and age, and SafeStay never books or takes payment.
- LLM summaries can still mis-attribute a correct number, or use a number written as a word, which the number check cannot catch. The tables are always shown next to the summaries.

## Submission

- ZIP name: `Group14-Seattle-GP2.zip`.
- Include: all code, `outputs/`, `cache/` (about 4 MB, under the 200 MB limit), `ai_transcripts/`, `.env.example`.
- Do **not** include: `.env` or `env`, `data/raw_incidents.parquet`, `.venv/`, `__pycache__/`.
- Every AI chat used during development goes in `ai_transcripts/` as a full PDF named `<Member>-<Tool>-<Number>.pdf`, with a row in the report's AI use appendix.
