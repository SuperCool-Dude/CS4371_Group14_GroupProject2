"""Task 6: rank Seattle months by historical weather and reported offences."""
import argparse
import calendar
import re
import pandas as pd
import config as C
from t2_outlook import month_number


def normalise_column(name):
    return re.sub(r'[^a-z0-9]', '', str(name).lower())


def find_column(df, candidates, explicit=None):
    if explicit is not None:
        if explicit not in df.columns:
            raise ValueError(f'Column {explicit!r} not found in {list(df.columns)}')
        return explicit
    lookup = {normalise_column(c): c for c in df.columns}
    return next((lookup[n] for n in candidates if n in lookup), None)


def load_temperature_data(path=C.TEMPERATURE, city_column=None, temp_column=None,
                          date_column=None, year_column=None, month_column=None, unit='F'):
    df = pd.read_csv(path)
    city = find_column(df, ['city', 'cityname', 'location'], city_column)
    temp = find_column(df, ['avgtemperature', 'averagetemperature', 'averagetemp', 'avgtemp',
                            'avgtemperaturef', 'avgtempf', 'temperaturef', 'tempf', 'temperature', 'temp', 'tavg'], temp_column)
    date = find_column(df, ['date', 'datetime', 'observationdate'], date_column)
    year = find_column(df, ['year', 'yr'], year_column)
    month = find_column(df, ['month', 'monthnumber', 'mo'], month_column)
    if city is None or temp is None or (date is None and (year is None or month is None)):
        raise ValueError(f'Unrecognised CSV layout: {list(df.columns)}. Pass explicit column options; see --help.')
    df = df[df[city].astype(str).str.strip().str.casefold() == C.CITY.casefold()].copy()
    if date:
        parsed = pd.to_datetime(df[date], errors='coerce')
        df['year'], df['month'] = parsed.dt.year, parsed.dt.month
    else:
        df['year'] = pd.to_numeric(df[year], errors='coerce')
        def parse_month(value):
            try:
                return month_number(value)
            except ValueError:
                try:
                    return month_number(int(float(value))) if float(value).is_integer() else None
                except (TypeError, ValueError, OverflowError):
                    return None
        df['month'] = df[month].map(parse_month)
    df['temp_f'] = pd.to_numeric(df[temp], errors='coerce')
    df['temp_f'] = df.temp_f.replace([-99, -999, -9999], float('nan'))
    if unit.upper() == 'C':
        df['temp_f'] = df.temp_f * 9 / 5 + 32
    elif unit.upper() != 'F':
        raise ValueError('Temperature unit must be F or C.')
    df = df[df.year.between(2020, 2024) & df.month.isin(C.MONTHS) & df.temp_f.between(-60, 140)]
    # Equal weight per year: first average observations within each year-month.
    per_year = df.groupby(['year', 'month']).temp_f.mean().unstack('month').reindex(
        index=range(2020, 2025), columns=C.MONTHS)
    if per_year.isna().any().any():
        missing = [(int(y), int(m)) for y in per_year.index for m in per_year.columns if pd.isna(per_year.loc[y, m])]
        raise ValueError(f'Missing Seattle temperature year-months: {missing}. Obtain complete 2020-2024 data; do not invent values.')
    return per_year.mean(axis=0).rename('avg_temperature_f').rename_axis('month').reset_index()


def calculate_monthly_incidents():
    df = pd.read_parquet(C.MONTHLY, columns=['neighbourhood', 'year', 'month', 'total_incidents'])
    df = df[df.year.isin(C.YEARS) & df.month.isin(C.MONTHS)]
    if df.duplicated(['neighbourhood', 'year', 'month']).any() or (df.groupby('neighbourhood').size() != 36).any():
        raise ValueError('Task 1 monthly grid is incomplete or contains duplicates.')
    city = df.groupby(['year', 'month']).total_incidents.sum().unstack('month').reindex(index=C.YEARS, columns=C.MONTHS)
    if city.isna().any().any():
        raise ValueError('Missing city incident year-months in Task 1 output.')
    return city.mean(axis=0).rename('avg_incidents').rename_axis('month').reset_index()


def minmax(series):
    span = series.max() - series.min()
    return (series - series.min()) / span if span else series * 0.0


def calculate_scores(df):
    df = df.copy()
    df['month_name'] = df.month.map(lambda m: calendar.month_name[int(m)])
    df['distance_from_70f'] = (df.avg_temperature_f - 70).abs()
    df['temperature_penalty'] = minmax(df.distance_from_70f)
    df['incident_penalty'] = minmax(df.avg_incidents)
    # Equal weights are a design choice, not an objective risk score.
    df['score'] = 0.5 * df.temperature_penalty + 0.5 * df.incident_penalty
    df = df.sort_values(['score', 'month']).reset_index(drop=True)
    df['rank'] = df.index + 1
    df['recommended'] = df['rank'] <= 3
    return df[['rank', 'month', 'month_name', 'avg_temperature_f', 'distance_from_70f',
               'avg_incidents', 'temperature_penalty', 'incident_penalty', 'score', 'recommended']]


def best_months(**temperature_options):
    temperatures = load_temperature_data(**temperature_options)
    incidents = calculate_monthly_incidents()
    return calculate_scores(temperatures.merge(incidents, on='month', validate='one_to_one'))


def main():
    parser = argparse.ArgumentParser()
    for option in ['city', 'temp', 'date', 'year', 'month']:
        parser.add_argument(f'--{option}-column')
    parser.add_argument('--unit', choices=['F', 'C'], default='F')
    args = parser.parse_args()
    C.make_dirs()
    df = best_months(**vars(args))
    df.to_csv(C.OUTPUTS / 't6_best_months.csv', index=False, float_format='%.4f')
    print(df.to_string(index=False))
    print('Recommended months:', ', '.join(df.head(3).month_name))


if __name__ == '__main__':
    main()
