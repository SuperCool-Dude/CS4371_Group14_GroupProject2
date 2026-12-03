"""Task 2: historical monthly outlook for Seattle."""
import calendar
import argparse
import pandas as pd
import config as C


def month_number(month):
    text = str(month).strip().lower()
    if text.isdigit() and 1 <= int(text) <= 12:
        return int(text)
    for m in C.MONTHS:
        if text in (calendar.month_name[m].lower(), calendar.month_abbr[m].lower()):
            return m
    raise ValueError('Use a month number 1-12 or an English month name.')


def calculate_monthly_averages(df, month):
    month = month_number(month)
    keys = ['neighbourhood', 'year', 'month']
    if df.duplicated(keys).any():
        raise ValueError('Task 1 output contains duplicate neighbourhood-year-month rows.')
    df = df[df.year.isin(C.YEARS) & df.month.isin(C.MONTHS)].copy()
    if df.empty or set(df.year) != set(C.YEARS):
        raise ValueError('Task 1 data must contain all three requested years.')
    if (df.groupby('neighbourhood').size() != len(C.YEARS) * 12).any():
        raise ValueError('Expected the complete 36-month grid from Task 1.')
    chosen = df[df.month == month].groupby('neighbourhood')[C.COUNTS].mean()
    chosen = chosen.rename(columns={'total_incidents': 'avg_incidents',
                                    'persons_count': 'avg_persons',
                                    'property_count': 'avg_property',
                                    'other_count': 'avg_other'})
    chosen['all_month_avg'] = df.groupby('neighbourhood')['total_incidents'].mean()
    city_total = chosen.avg_incidents.sum()
    chosen['city_share_pct'] = chosen.avg_incidents / city_total * 100 if city_total else 0.0
    chosen['seasonal_ratio'] = chosen.avg_incidents / chosen.all_month_avg.replace(0, float('nan'))
    return chosen.reset_index()


def generate_rankings(table):
    most = table.sort_values(['avg_incidents', 'neighbourhood'], ascending=[False, True]).head(5)
    seasonal = table.dropna(subset=['seasonal_ratio']).sort_values(
        ['seasonal_ratio', 'neighbourhood'], ascending=[False, True]).head(5)
    fewest = table.sort_values(['avg_incidents', 'neighbourhood']).head(5)
    def labelled(frame, group):
        return frame.assign(group=group, rank=range(1, len(frame) + 1))
    return pd.concat([labelled(most, 'most_reported'), labelled(seasonal, 'seasonal_increase'),
                      labelled(fewest, 'fewest_reported')], ignore_index=True)[
        ['group', 'rank', 'neighbourhood', 'avg_incidents', 'avg_persons', 'avg_property',
         'avg_other', 'city_share_pct', 'all_month_avg', 'seasonal_ratio']]


def generate_llm_summary(ranked):
    """Adapter: confirm these argument signatures with Member 3."""
    try:
        from llm import call_llm, number_check, find_unsupported_numbers
    except ImportError:
        return None, 'Shared LLM module unavailable; displaying the data table only.'
    rows_csv = ranked.to_csv(index=False, float_format='%.2f')
    system = ('Summarize only the provided historical reported-offence data. '
              'Do not equate counts with personal risk or label neighbourhoods dangerous. '
              'Use only numbers exactly as shown in the provided CSV. '
              'Do not calculate new numbers, invent facts or include a numbered list. '
              'Explain that these are historical averages, not predictions. '
              'Always call them "reported incidents". Column meanings: group = which list the row '
              'belongs to (most_reported, seasonal_increase, fewest_reported); avg_incidents = average '
              'reported incidents in this month across 2022-2024; avg_persons, avg_property, avg_other = '
              'that average split by category (crimes against persons, property, other); city_share_pct = '
              'percent of the city total for this month; all_month_avg = average over all twelve months; '
              'seasonal_ratio = avg_incidents / all_month_avg (above 1 means more reports than usual in this month).')
    base_user = 'Write a short traveler-friendly summary using only these rows:\n' + rows_csv
    user = base_user
    try:
        for _ in range(2):
            answer = call_llm(system, user)
            # Every number must appear in the exact CSV sent to the model; a number
            # rounded to 0 or 1 decimals (472.33 -> 472 or 472.3) also counts.
            if isinstance(answer, str) and answer.strip() and number_check(answer, rows_csv, allowed=(2022, 2024), tolerance=(0, 1)) is True:
                return answer.strip(), 'passed'
            # Retry with feedback; an identical prompt would just return the cached answer.
            bad = find_unsupported_numbers(answer or '', rows_csv, allowed=(2022, 2024), tolerance=(0, 1))
            user = (base_user + '\n\nYour previous draft used numbers that are not in the rows ('
                    + ', '.join(bad[:10]) + '). Rewrite it using only numbers copied from the rows, '
                    'and do not add up or derive new numbers.')
    except Exception as exc:
        return None, f'LLM unavailable or adapter mismatch ({type(exc).__name__}); table only.'
    return None, 'LLM summary did not pass number validation; table only.'


def get_outlook(month, include_summary=True):
    """Return full neighbourhood table, ranked rows, top-five names and checked summary."""
    m = month_number(month)
    data = pd.read_parquet(C.MONTHLY, columns=['neighbourhood', 'year', 'month', *C.COUNTS])
    table = calculate_monthly_averages(data, m)
    ranked = generate_rankings(table).round(2)
    if include_summary:
        summary, status = generate_llm_summary(ranked)
    else:
        summary, status = None, 'Summary not requested.'
    return {'month': m, 'all_neighbourhoods': table, 'rankings': ranked,
            'top_5_most': ranked.loc[ranked.group == 'most_reported', 'neighbourhood'].tolist(),
            'summary': summary, 'summary_status': status}


def export_outlook(month):
    C.make_dirs()
    result = get_outlook(month)
    label = calendar.month_name[result['month']].lower()
    result['rankings'].to_csv(C.OUTPUTS / f't2_outlook_{label}.csv', index=False, float_format='%.2f')
    text = result['summary'] or result['summary_status']
    (C.OUTPUTS / f't2_summary_{label}.md').write_text(
        f'# Seattle monthly outlook — {label.title()}\n\n{text}\n\n'
        f'Source: neighbourhood_month.parquet; see t2_outlook_{label}.csv. '
        'Historical reported-offence counts are not personal safety predictions.\n', encoding='utf-8')
    print(result['rankings'].to_string(index=False))
    print(result['summary_status'])
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('month', nargs='*', default=['July', 'December'])
    args = parser.parse_args()
    for month in args.month:
        export_outlook(month)
