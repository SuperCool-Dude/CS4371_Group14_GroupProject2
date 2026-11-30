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
