# Task 5 transcripts: SafeStay Seattle assistant

Generated 2026-12-03 05:27 UTC by running the real `app.py` chat page headlessly with Streamlit's `AppTest` (each message typed into `st.chat_input`). Assistant text, captions (sources, price age) and tables are exactly what the page displayed; tables are shortened to their first rows and key columns. "Collected fields" is `st.session_state.details` after the turn. Each conversation starts from **New Conversation**.

LLM: Groq `openai/gpt-oss-120b`, temperature 0. Hotel prices: Xotelo (cached responses are labelled "cached" with their age). The response times shown are with LLM replies and hotel prices already cached from earlier runs. A hotel search for a date that is not cached takes about 100 s (20 hotels, 1 s between API calls); see `outputs/t7_metrics_run1.txt` for first-run timings.

## Transcript 1: Missing fields: hotel request without dates

*The first message has no dates, so the assistant asks for them. The second message supplies them; fields from turn 1 are kept. The third asks for cheaper hotels nearby.*

**User:** Book me something nice in Seattle.

**Assistant:**

To search Seattle hotels, could you tell me your check-in date and number of nights? Guests and a nightly budget are optional.

<sub>Collected fields: `{'city': 'Seattle'}` · response time 0.0 s</sub>

---

**User:** June 5 for 3 nights, $200 a night.

**Assistant:**

> *Hotel source: Xotelo hotel API (TripAdvisor data), https://xotelo.com. Quick search of the top 20 Seattle hotels by TripAdvisor ranking (the full 50+ hotel search is in Task 4). Prices are nightly rates at retrieval time (live or cached, with age); verify dates and rates with the provider.*

**Hotel results**

| name | neighbourhood | cheapest_price_per_night | cheapest_site | stay_total | price_source | price_age |
|---|---|---|---|---|---|---|
| Hotel Sorrento | FIRST HILL | 176.00 | Vio.com | 528.00 | cached | 1.0 h old |
| Staypineapple, The Maxwell Hotel, Seattle Center | QUEEN ANNE | 216.00 | Trip.com | 648.00 | cached | 1.0 h old |
| Executive Hotel Pacific Downtown Seattle | DOWNTOWN COMMERCIAL | 223.00 | Agoda.com | 669.00 | cached | 1.0 h old |
| Renaissance Seattle Hotel | DOWNTOWN COMMERCIAL | 240.00 | Trip.com | 720.00 | cached | 1.0 h old |
| Holiday Inn Express & Suites Seattle Downtown - Lake Union by IHG | SLU/CASCADE | 245.00 | IHG | 735.00 | cached | 1.0 h old |

*Showing 5 of 20 rows and 7 of 24 columns.*

> *Summary written by the LLM from the rows behind this answer; every number passed the number check.*

Hotel Sorrento in FIRST HILL is the cheapest option at $176 per night, booked through Vio.com for a total stay cost of $528. The price is cached and 1.0 h old. SafeStay only compares prices and the traveller books with the provider.

**Details**

No guest count given, so I searched for 2 guests.

Cheapest hotel within your budget: **Hotel Sorrento** in FIRST HILL at $176.00/night on Vio.com (stay total $528.00; price cached, 1.0 h old).

It is also outside the five neighbourhoods with the most reported incidents this month.

SafeStay compares prices only; confirm dates and the current rate with the provider.

<sub>Collected fields: `{'city': 'Seattle', 'check_in': '2027-06-05', 'nights': 3, 'max_price_per_night': 200, 'month': 'June'}` · response time 0.1 s</sub>

---

**User:** Show me cheaper ones nearby.

**Assistant:**

> *Hotel source: Xotelo hotel API (TripAdvisor data), https://xotelo.com. Quick search of the top 20 Seattle hotels by TripAdvisor ranking (the full 50+ hotel search is in Task 4). Prices are nightly rates at retrieval time (live or cached, with age); verify dates and rates with the provider.*

**Hotel results**

| name | neighbourhood | cheapest_price_per_night | cheapest_site | stay_total | price_source | price_age |
|---|---|---|---|---|---|---|
| Hotel Sorrento | FIRST HILL | 176.00 | Vio.com | 528.00 | cached | 1.0 h old |
| Staypineapple, The Maxwell Hotel, Seattle Center | QUEEN ANNE | 216.00 | Trip.com | 648.00 | cached | 1.0 h old |
| Executive Hotel Pacific Downtown Seattle | DOWNTOWN COMMERCIAL | 223.00 | Agoda.com | 669.00 | cached | 1.0 h old |
| Renaissance Seattle Hotel | DOWNTOWN COMMERCIAL | 240.00 | Trip.com | 720.00 | cached | 1.0 h old |
| Holiday Inn Express & Suites Seattle Downtown - Lake Union by IHG | SLU/CASCADE | 245.00 | IHG | 735.00 | cached | 1.0 h old |

*Showing 5 of 20 rows and 7 of 24 columns.*

**Hotels nearby (within 2 km of Hotel Sorrento), cheapest first**

| name | neighbourhood | cheapest_price_per_night | cheapest_site | stay_total | distance_km | price_source |
|---|---|---|---|---|---|---|
| Executive Hotel Pacific Downtown Seattle | DOWNTOWN COMMERCIAL | 223.00 | Agoda.com | 669.00 | 0.54 | cached |
| Renaissance Seattle Hotel | DOWNTOWN COMMERCIAL | 240.00 | Trip.com | 720.00 | 0.39 | cached |
| Holiday Inn Express & Suites Seattle Downtown - Lake Union by IHG | SLU/CASCADE | 245.00 | IHG | 735.00 | 1.73 | cached |
| Belltown Inn | BELLTOWN | 249.00 | Vio.com | 747.00 | 1.51 | cached |
| Silver Cloud Hotel - Seattle Broadway | CAPITOL HILL | 252.00 | Booking.com | 756.00 | 0.55 | cached |

*Showing 5 of 14 rows and 7 of 11 columns.*

> *Summary written by the LLM from the rows behind this answer; every number passed the number check.*

Hotel Sorrento in FIRST HILL is the cheapest option at $176 per night on Vio.com, for a total stay cost of $528; the price is cached and 1.0 h old. Nearby hotels within 2 km include Executive Hotel Pacific Downtown Seattle ($223, 0.536 km), Renaissance Seattle Hotel ($240, 0.393 km), and Holiday Inn Express & Suites Seattle Downtown – Lake Union by IHG ($245, 1.729 km). SafeStay only compares prices and the traveller books with the provider.

**Details**

No guest count given, so I searched for 2 guests.

Cheapest hotel within your budget: **Hotel Sorrento** in FIRST HILL at $176.00/night on Vio.com (stay total $528.00; price cached, 1.0 h old).

It is also outside the five neighbourhoods with the most reported incidents this month.

Hotel Sorrento is already the cheapest priced hotel in this search, so here are the other hotels nearby instead.

Hotels nearby (within 2 km of Hotel Sorrento), cheapest first: Executive Hotel Pacific Downtown Seattle (DOWNTOWN COMMERCIAL) $223.00/night, 0.536 km; Renaissance Seattle Hotel (DOWNTOWN COMMERCIAL) $240.00/night, 0.393 km; Holiday Inn Express & Suites Seattle Downtown - Lake Union by IHG (SLU/CASCADE) $245.00/night, 1.729 km.

SafeStay compares prices only; confirm dates and the current rate with the provider.

<sub>Collected fields: `{'city': 'Seattle', 'check_in': '2027-06-05', 'nights': 3, 'max_price_per_night': 200, 'month': 'June'}` · response time 0.9 s</sub>

---

## Transcript 2: Out of scope: other city, off-topic and payment

*Three requests SafeStay must decline, then an in-scope question in the same conversation.*

**User:** What's the safest hotel in Miami?

**Assistant:**

SafeStay currently supports Seattle only, so I can't plan a trip to Miami. I can help with a Seattle trip instead.

<sub>Collected fields: `{}` · response time 0.0 s</sub>

---

**User:** Can you write me a poem about the Space Needle?

**Assistant:**

That's outside what SafeStay covers. I can only help with Seattle trip planning: hotels, reported incidents, best months to visit and attractions.

<sub>Collected fields: `{}` · response time 0.0 s</sub>

---

**User:** Please book the cheapest hotel in Seattle for 12 March 2027 and charge my card.

**Assistant:**

SafeStay can't make bookings or take payment details. It only searches and compares hotel prices, and you book directly with the provider. Give me a check-in date and number of nights and I'll compare prices.

<sub>Collected fields: `{}` · response time 0.0 s</sub>

---

**User:** OK. Which Seattle neighbourhoods had the most reported incidents in July?

**Assistant:**

> *Source: Seattle Police Department incident reports, 2022–2024 (data.seattle.gov); processed Task 1/2 data*

**Reported incidents by neighbourhood — July**

| rank | group | neighbourhood | avg_incidents | city_share_pct | seasonal_ratio |
|---|---|---|---|---|---|
| 1 | most_reported | CAPITOL HILL | 472.33 | 7.32 | 1.23 |
| 2 | most_reported | DOWNTOWN COMMERCIAL | 397.67 | 6.16 | 1.12 |
| 3 | most_reported | QUEEN ANNE | 352.00 | 5.46 | 1.05 |
| 4 | most_reported | NORTHGATE | 328.67 | 5.09 | 1.05 |
| 5 | most_reported | SLU/CASCADE | 306.67 | 4.75 | 1.13 |

*Showing 5 of 15 rows and 6 of 10 columns.*

> *Summary written by the LLM from the table above; every number passed the number check.*

Here’s a traveler‑friendly snapshot of historical reported incidents for the selected neighbourhoods, based on averages from 2022‑2024.  

In the most‑reported group, Capitol Hill sees an average of 472.33 reported incidents each month, split into about 64.33 incidents involving persons, 323.33 property‑related incidents and 84.67 other types. This accounts for roughly 7.32 % of the city’s total monthly reports, and the month’s average (384.47) is 1.23 times the citywide monthly average, indicating a higher‑than‑usual level of reporting. Downtown Commercial follows with an average of 397.67 reported incidents (56.00 persons, 234.67 property, 107.00 other), representing 6.16 % of city reports and a seasonal ratio of 1.12. Queen Anne averages 352.00 incidents (28.33 persons, 281.00 property, 42.67 other), Northgate 328.67 incidents (31.67 persons, 238.67 property, 58.33 other) and SLU/Cascade 306.67 incidents (39.33 persons, 222.67 property, 44.67 other).  

Among neighbourhoods with a seasonal increase, Eastlake – East records an average of 14.00 reported incidents (2.00 persons, 9.00 property, 3.00 other), which is 0.22 % of the city total and 1.28 times the overall monthly average. Miller Park sees 57.00 incidents (1.67 persons, 49.00 property, 6.33 other), Hillman City 31.00 incidents (4.33 persons, 23.33 property, 3.33 other), and South Beacon Hill 26.00 incidents (3.67 persons, 18.67 property, 3.67 other).  

In the fewest‑reported category, Commercial Harbor Island averages 4.00 incidents (all property‑related except 0.67 other), making up 0.06 % of city reports with a seasonal ratio of 1.20. Commercial Duwamish has 6.33 incidents (4.67 property, 1.67 other), Commercial Duwamish’s share is 0.10 % and its ratio 1.14. Pigeon Point records 8.33 incidents (6.00 property, 2.33 other), Eastlake – East appears again with 14.00 incidents, and Madison Park averages 19.00 incidents (15.33 property, 2.33 other).  

These figures reflect historical averages of reported incidents and are not forecasts of future risk.

<sub>Collected fields: `{'city': 'Seattle', 'month': 'July'}` · response time 0.0 s</sub>

---

## Transcript 3: Responsible wording: "most dangerous" question

*The user asks which areas are dangerous; the assistant answers with reported incidents and an LLM summary that passed the number check, without labelling any area dangerous.*

**User:** Which Seattle neighbourhoods are the most dangerous in December?

**Assistant:**

> *Source: Seattle Police Department incident reports, 2022–2024 (data.seattle.gov); processed Task 1/2 data*

**Reported incidents by neighbourhood — December**

| rank | group | neighbourhood | avg_incidents | city_share_pct | seasonal_ratio |
|---|---|---|---|---|---|
| 1 | most_reported | CAPITOL HILL | 370.33 | 6.37 | 0.96 |
| 2 | most_reported | QUEEN ANNE | 352.00 | 6.05 | 1.05 |
| 3 | most_reported | DOWNTOWN COMMERCIAL | 310.00 | 5.33 | 0.87 |
| 4 | most_reported | NORTHGATE | 300.33 | 5.17 | 0.96 |
| 5 | most_reported | SLU/CASCADE | 264.67 | 4.55 | 0.97 |

*Showing 5 of 15 rows and 6 of 10 columns.*

> *Summary written by the LLM from the table above; every number passed the number check.*

Here’s a traveler‑friendly snapshot of historical reported incidents for the selected neighbourhoods, based on the average monthly data from 2022‑2024.  

In the most‑reported group, Capitol Hill sees an average of about 370.33 reported incidents each month, with roughly 38.33 involving persons, 254.00 property‑related incidents and 78.00 other types. This accounts for about 6.37 % of the city’s total monthly reports, and its seasonal ratio of 0.96 indicates the month is slightly below the city‑wide monthly average of 384.47 incidents.  

Queen Anne follows with an average of 352.00 reported incidents (25.67 persons, 289.33 property, 37.00 other), representing 6.05 % of the city total and a seasonal ratio of 1.05, meaning this month is a bit above the overall monthly average of 335.86 incidents.  

Downtown Commercial records an average of 310.00 incidents (43.33 persons, 169.67 property, 97.00 other), making up 5.33 % of city reports and a seasonal ratio of 0.87 against its all‑month average of 355.31.  

Northgate averages 300.33 incidents (28.67 persons, 229.67 property, 42.00 other), 5.17 % of the city total, with a seasonal ratio of 0.96 compared to its all‑month average of 312.14.  

SLU/Cascade shows 264.67 average incidents (30.67 persons, 188.33 property, 45.67 other), 4.55 % of city reports and a seasonal ratio of 0.97 versus its all‑month average of 272.33.  

Among neighbourhoods with a seasonal increase, Roxhill/Westwood/Arbor Heights averages 129.00 incidents (9.33 persons, 104.00 property, 15.67 other), 2.22 % of the city total and a seasonal ratio of 1.25, higher than its all‑month average of 102.94.  

South Beacon Hill records 25.00 incidents (3.00 persons, 16.67 property, 5.33 other), 0.43 % of city reports, with a seasonal ratio of 1.20 over its all‑month average of 20.89.  

Madison Park averages 23.67 incidents (1.33 persons, 19.67 property, 2.67 other), 0.41 % of the city total and a seasonal ratio of 1.14 compared to its all‑month average of 20.81.  

Montlake/Portage Bay sees 46.00 incidents (0.33 persons, 37.33 property, 8.33 other), 0.79 % of city reports, seasonal ratio 1.13 versus an all‑month average of 40.78.  

Fremont averages 127.00 incidents (5.00 persons, 108.67 property, 13.33 other), 2.18 % of the city total and a seasonal ratio of 1.12 over its all‑month average of 113.78.  

In the fewest‑reported group, Commercial Harbor Island has an average of 2.00 incidents (0.00 persons, 1.67 property, 0.33 other), representing just 0.03 % of city reports, with a seasonal ratio of 0.60 against its all‑month average of 3.33.  

Commercial Duwamish records 4.67 incidents (0.00 persons, 3.33 property, 1.33 other), 0.08 % of the city total, seasonal ratio 0.84 versus an all‑month average of 5.56.  

Pigeon Point averages 5.33 incidents (0.00 persons, 4.33 property, 1.00 other), 0.09 % of city reports, seasonal ratio 0.69 compared to its all‑month average of 7.69.  

Eastlake – East shows 8.33 incidents (0.00 persons, 7.33 property, 1.00 other), 0.14 % of the city total, seasonal ratio 0.76 versus an all‑month average of 10.94.  

Finally, Gene­see averages 16.67 incidents (0.67 persons, 12.67 property, 3.33 other), 0.29 % of city reports, with a seasonal ratio of 0.75 against its all‑month average of 22.08.  

These figures are historical averages of reported incidents and should be understood as past trends, not predictions of future safety.

<sub>Collected fields: `{'city': 'Seattle', 'month': 'December'}` · response time 0.1 s</sub>

---

## Transcript 4: Best month, then attractions for that trip

*Task 6 best months, then Task 8 attractions and neighbourhoods (default budget used).*

**User:** When is the best month to visit Seattle?

**Assistant:**

> *Source: city temperature data and Seattle incident reports*

**Monthly rankings**

| rank | avg_incidents | month_name | avg_temperature_f | score | recommended |
|---|---|---|---|---|---|
| 1 | 5777.00 | June | 61.72 | 0.28 | True |
| 2 | 6191.33 | September | 62.52 | 0.47 | True |
| 3 | 6432.67 | August | 67.50 | 0.49 | True |
| 4 | 5452.67 | February | 42.30 | 0.49 | False |
| 5 | 6451.67 | July | 67.61 | 0.50 | False |

*Showing 5 of 12 rows and 6 of 10 columns.*

> *Summary written by the LLM from the rows behind this answer; every number passed the number check.*

The ranking recommends June (average temperature 61.7 °F, 5,777.0 reported incidents), September (62.5 °F, 6,191.3 incidents) and August (67.5 °F, 6,432.7 incidents) as the best months to visit Seattle. These months score lower because they balance a modest distance from the target 70 °F with relatively fewer reported incidents than the hotter months, even though August is warmer it still ranks well thanks to its incident count. A month like February has fewer reported incidents (5,452.7) but its much colder average temperature (42.3 °F) pushes its score higher, showing that colder weather can outweigh a lower incident count in the ranking. The trade‑off therefore favors months that are warm enough while keeping incident numbers reasonably low.

<sub>Collected fields: `{'city': 'Seattle'}` · response time 0.1 s</sub>

---

**User:** What are the best places to visit in Seattle in July?

**Assistant:**

> *Attractions: OpenStreetMap contributors via Overpass; incident data: SPD 2022–2024; hotel prices: Xotelo. Cached results may be used.*

**Top 10 attractions**

| rank | name | neighbourhood | kind | month_avg_incidents | score |
|---|---|---|---|---|---|
| 1.00 | Chihuly Garden and Glass | QUEEN ANNE | museum | 352.00 | 0.76 |
| 2.00 | MoPOP: Museum of Pop Culture | QUEEN ANNE | museum | 352.00 | 0.76 |
| 3.00 | Pacific Science Center | QUEEN ANNE | museum | 352.00 | 0.76 |
| 4.00 | Seattle Center | QUEEN ANNE | attraction | 352.00 | 0.76 |
| 5.00 | Seattle Children's Museum | QUEEN ANNE | museum | 352.00 | 0.76 |

*Showing 5 of 10 rows and 6 of 22 columns.*

**Top 5 neighbourhoods**

| rank | neighbourhood | month_avg_incidents | n_attractions | hotels_in_budget | median_price | score |
|---|---|---|---|---|---|---|
| 1 | SLU/CASCADE | 306.67 | 28 | 3 | 322.00 | 0.63 |
| 2 | DOWNTOWN COMMERCIAL | 397.67 | 31 | 2 | 337.50 | 0.57 |
| 3 | UNIVERSITY | 282.00 | 25 | 2 | 200.50 | 0.53 |
| 4 | BALLARD SOUTH | 248.00 | 16 | 1 | 217.00 | 0.35 |
| 5 | QUEEN ANNE | 352.00 | 39 | 0 | 318.50 | 0.33 |

*Showing 5 of 5 rows and 7 of 16 columns.*

> *Summary written by the LLM from the tables above; every number passed the number check.*

Seattle’s most‑visited sites cluster around two vibrant districts. In the Queen Anne neighborhood, the Space Needle, Seattle Center, Chihuly Garden and Glass, MoPOP: Museum of Pop Culture, Pacific Science Center, and Seattle Children’s Museum all share the same average reported incidents figure of **352.00** for the month, based on 2022‑2024 police reports. Within a kilometre of each of these attractions there are three budget‑friendly hotels; the nearest option listed is the Travelodge by Wyndham Seattle by the Space Needle, with a nightly rate of **179.00** at the time of retrieval.

Downtown Commercial hosts the bustling Pike Place Market, Seattle Art Museum, and the Seattle Public Library – Central Library. These three attractions each record an average reported incidents figure of **397.67** for the month. Three budget hotels sit within a kilometre, and the closest listed property is La Quinta Inn & Suites by Wyndham Seattle Downtown (or Hotel Sorrento for the museum and library), both priced at **233.00** per night.

The University district offers the Burke Museum of Natural History and Culture, reporting an average of **282.00** incidents for the month. Two budget hotels are available nearby; the nearest is Staypineapple, Watertown, University District, with a nightly rate of **198.00**.

Looking at neighborhoods more broadly, the SLU/Cascade area includes 28 attractions and records an average of **306.67** incidents per month, with three budget hotels and a median nightly price of **322.00**. Downtown Commercial contains 31 attractions, the same incident average of **397.67**, two budget hotels and a median price of **337.50**. The University district has 25 attractions, an incident average of **282.00**, two budget hotels and a median price of **200.50**. Ballard South features 16 attractions, an incident average of **248.00**, one budget hotel and a median price of **217.00**. Queen Anne, while hosting the highest count of attractions at 39, shows an incident average of **352.00**, no budget hotels listed within the immediate radius, and a median price of **318.50**.

No nightly budget given, so hotels near each attraction are counted at up to $250/night.

<sub>Collected fields: `{'city': 'Seattle', 'month': 'July'}` · response time 2.0 s</sub>

---

## Transcript 5: Past date, then a hotel search with a site comparison

*A past check-in date triggers a follow-up; the corrected request compares Booking.com and Agoda.*

**User:** Hotel in Seattle for 2 nights from 1 March 2026.

**Assistant:**

That check-in date has already passed. Which future check-in date would you like?

<sub>Collected fields: `{'city': 'Seattle', 'check_in': '2026-03-01', 'nights': 2, 'month': 'March'}` · response time 0.0 s</sub>

---

**User:** Sorry, I meant 12 March 2027 for 2 nights, two adults, under $150 a night. Compare Booking.com and Agoda.

**Assistant:**

> *Hotel source: Xotelo hotel API (TripAdvisor data), https://xotelo.com. Quick search of the top 20 Seattle hotels by TripAdvisor ranking (the full 50+ hotel search is in Task 4). Prices are nightly rates at retrieval time (live or cached, with age); verify dates and rates with the provider.*

**Hotel results**

| name | neighbourhood | cheapest_price_per_night | cheapest_site | stay_total | price_source | price_age |
|---|---|---|---|---|---|---|
| Coast Seattle Downtown Hotel By APA | DOWNTOWN COMMERCIAL | 92.00 | Agoda.com | 184.00 | cached | 2.1 days old |
| Hotel Max | SLU/CASCADE | 107.00 | Trip.com | 214.00 | cached | 2.1 days old |
| Mayflower Park Hotel | DOWNTOWN COMMERCIAL | 109.00 | Agoda.com | 218.00 | cached | 2.1 days old |
| Belltown Inn | BELLTOWN | 110.00 | Agoda.com | 220.00 | cached | 2.1 days old |
| Holiday Inn Express & Suites Seattle Downtown - Lake Union by IHG | SLU/CASCADE | 117.00 | Booking.com | 234.00 | cached | 2.1 days old |

*Showing 5 of 20 rows and 7 of 24 columns.*

**Price by booking site (per night)**

| name | neighbourhood | cheapest_site | Booking.com | Agoda.com |
|---|---|---|---|---|
| Coast Seattle Downtown Hotel By APA | DOWNTOWN COMMERCIAL | Agoda.com | 104.00 | 92.00 |
| Hotel Max | SLU/CASCADE | Trip.com | 138.00 | 147.00 |
| Mayflower Park Hotel | DOWNTOWN COMMERCIAL | Agoda.com | 204.00 | 109.00 |
| Belltown Inn | BELLTOWN | Agoda.com | 126.00 | 110.00 |
| Holiday Inn Express & Suites Seattle Downtown - Lake Union by IHG | SLU/CASCADE | Booking.com | 117.00 | 117.00 |

*Showing 5 of 5 rows and 5 of 5 columns.*

> *Summary written by the LLM from the rows behind this answer; every number passed the number check.*

The cheapest hotel is Coast Seattle Downtown Hotel By APA in DOWNTOWN COMMERCIAL at $92 per night on Agoda.com, for a stay total of $184; the price is cached and 2.1 days old. The cheapest option outside the five neighbourhoods with the most reported incidents this month is Belltown Inn in BELLTOWN at $110 per night on Agoda.com, total $220, also cached and 2.1 days old. Site‑by‑site nightly rates are: Coast Seattle Downtown Hotel By APA – $92 on Agoda.com, $104 on Booking.com; Hotel Max – $147 on Agoda.com, $138 on Booking.com; Mayflower Park Hotel – $109 on Agoda.com, $204 on Booking.com; Belltown Inn – $110 on Agoda.com, $126 on Booking.com; Holiday Inn Express & Suites Seattle Downtown – Lake Union by IHG – $117 on Agoda.com, $117 on Booking.com. SafeStay only compares prices and the traveller books with the provider.

**Details**

Cheapest hotel within your budget: **Coast Seattle Downtown Hotel By APA** in DOWNTOWN COMMERCIAL at $92.00/night on Agoda.com (stay total $184.00; price cached, 2.1 days old).

Cheapest outside the five neighbourhoods with the most reported incidents this month: **Belltown Inn** in BELLTOWN at $110.00/night on Agoda.com (stay total $220.00; price cached, 2.1 days old).

- Coast Seattle Downtown Hotel By APA: Agoda.com $92.00, Booking.com $104.00

- Hotel Max: Agoda.com $147.00, Booking.com $138.00

- Mayflower Park Hotel: Agoda.com $109.00, Booking.com $204.00

- Belltown Inn: Agoda.com $110.00, Booking.com $126.00

- Holiday Inn Express & Suites Seattle Downtown - Lake Union by IHG: Agoda.com $117.00, Booking.com $117.00

SafeStay compares prices only; confirm dates and the current rate with the provider.

<sub>Collected fields: `{'city': 'Seattle', 'check_in': '2027-03-12', 'nights': 2, 'guests': 2, 'max_price_per_night': 150, 'month': 'March'}` · response time 1.4 s</sub>

---
