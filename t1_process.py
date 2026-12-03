"""Task 1: clean and aggregate the incident records with Spark."""
import json
import math
import config as C


def ring_contains(x, y, ring):
    """Ray casting with points on polygon edges treated as inside."""
    inside = False
    for a, b in zip(ring, ring[1:] + ring[:1]):
        x1, y1 = a[:2]
        x2, y2 = b[:2]
        if (min(x1, x2) <= x <= max(x1, x2) and
                min(y1, y2) <= y <= max(y1, y2)):
            cross = (x - x1) * (y2 - y1) - (y - y1) * (x2 - x1)
            if abs(cross) < 1e-12:
                return True
        if (y1 > y) != (y2 > y):
            crossing = x1 + (y - y1) * (x2 - x1) / (y2 - y1)
            if x < crossing:
                inside = not inside
    return inside


def load_polygons(path):
    """Read WGS84 Polygon/MultiPolygon coordinates; retain holes."""
    obj = json.loads(path.read_text(encoding='utf-8'))
    polygons = []
    for feature in obj['features']:
        geo = feature['geometry']
        if not geo:
            continue
        if geo['type'] == 'Polygon':
            parts = [geo['coordinates']]
        elif geo['type'] == 'MultiPolygon':
            parts = geo['coordinates']
        else:
            raise ValueError(f"Unexpected geometry: {geo['type']}")
        for rings in parts:
            if not rings or not rings[0]:
                continue
            xs, ys = zip(*[(p[0], p[1]) for p in rings[0]])
            if any(not (-180 <= x <= 180 and -90 <= y <= 90)
                   for x, y in zip(xs, ys)):
                raise ValueError('Boundary must use longitude/latitude (WGS84).')
            polygons.append((min(xs), max(xs), min(ys), max(ys), rings))
    if not polygons:
        raise ValueError('No city polygons found.')
    return polygons


def inside_city(lon, lat, polygons):
    if lon is None or lat is None or not math.isfinite(lon) or not math.isfinite(lat):
        return False
    for xmin, xmax, ymin, ymax, rings in polygons:
        if xmin <= lon <= xmax and ymin <= lat <= ymax:
            if ring_contains(lon, lat, rings[0]) and not any(
                    ring_contains(lon, lat, hole) for hole in rings[1:]):
                return True
    return False


def main():
    from pyspark.sql import SparkSession, Window, functions as F, types as T
    C.make_dirs()
    spark = (
    SparkSession.builder
    .appName("SafeStay Seattle Task 1")
    .master("local[*]")
    .config("spark.sql.shuffle.partitions", "16")
    .config(
        "spark.sql.session.timeZone",
        "America/Los_Angeles"
    )
    .getOrCreate()
)
    try:
        # Materialize each stage to avoid recounting the full pipeline repeatedly.
        df = spark.read.parquet(str(C.RAW)).cache()
        n = df.count()
        log = [f'Raw rows: {n}', 'Unit: one unique offence ID within a report']

        def step(new_df, label):
            nonlocal df, n
            new_df = new_df.cache()
            after = new_df.count()
            log.append(f'{label}: before={n}, removed={n-after}, after={after}')
            df.unpersist()
            df, n = new_df, after

        step(df.dropDuplicates(), 'Exact duplicate rows')
        step(df.filter(F.col('offense_date').isNotNull() &
                       F.try_to_timestamp('offense_date').isNotNull()), 'Missing or invalid offence dates')
        df = df.withColumn('incident_date', F.try_to_timestamp('offense_date'))
        step(df.filter(F.year('incident_date').isin(C.YEARS)), 'Outside 2022-2024')
        df = df.withColumn('neighbourhood', F.upper(F.trim('neighborhood')))
        # Placeholders: the listed values, plus anything with no letters at all
        # (the raw data uses "-" for 345 rows with no neighbourhood).
        step(df.filter(F.col('neighbourhood').isNotNull() &
                       ~F.col('neighbourhood').isin('', 'UNKNOWN', 'UNASSIGNED', 'N/A', 'NULL', 'OUTSIDE CITY') &
                       F.col('neighbourhood').rlike('[A-Z]')),
             'Missing or unusable neighbourhood')
        # try_cast safely handles nonnumeric strings under Spark ANSI mode.
        df = (df.withColumn('lat', F.expr('try_cast(latitude as double)'))
                .withColumn('lon', F.expr('try_cast(longitude as double)')))
        step(df.filter(F.col('lat').between(-90, 90) & F.col('lon').between(-180, 180) &
                       ~F.isnan('lat') & ~F.isnan('lon') &
                       ~((F.col('lat') == 0) & (F.col('lon') == 0))), 'Invalid coordinates')
        polygons = spark.sparkContext.broadcast(load_polygons(C.BOUNDARY))
        in_city = F.udf(lambda lon, lat: inside_city(lon, lat, polygons.value), T.BooleanType())
        step(df.filter(in_city('lon', 'lat')), 'Outside Seattle city limits')
        # A report can contain several genuine offences. Do not deduplicate by
        # report number alone. Missing identifiers retain exact-row dedup only.
        identified = (F.col('report_number').isNotNull() & (F.trim('report_number') != '') &
                      F.col('offense_id').isNotNull() & (F.trim('offense_id') != ''))
        # Prefer the newest reported version, then deterministic lexical ties.
        w = Window.partitionBy('report_number', 'offense_id').orderBy(
            F.col('report_date_time').desc_nulls_last(),
            *[F.col(c).asc_nulls_last() for c in C.FIELDS])
        unique = (df.filter(identified).withColumn('_rn', F.row_number().over(w))
                  .filter(F.col('_rn') == 1).drop('_rn'))
        step(unique.unionByName(df.filter(~identified)), 'Duplicate report/offence identifier pairs')
        if n == 0:
            raise RuntimeError('All records removed. Inspect the inputs and cleaning criteria.')
        category = F.upper(F.trim('nibrs_crime_against_category'))
        df = (df.withColumn('category', F.when(category.isin('PERSON', 'PERSONS'), 'persons')
                            .when(category == 'PROPERTY', 'property').otherwise('other'))
              .withColumn('year', F.year('incident_date'))
              .withColumn('month', F.month('incident_date'))
              .withColumn('offence', F.upper(F.trim('offense_sub_category'))))
        keys = ['neighbourhood', 'year', 'month']
        totals = df.groupBy(*keys).agg(
            F.count('*').alias('total_incidents'),
            *[F.sum(F.when(F.col('category') == c, 1).otherwise(0)).alias(f'{c}_count')
              for c in ('persons', 'property', 'other')])
        offence_counts = (df.filter(F.col('offence').isNotNull() & (F.col('offence') != ''))
                          .groupBy(*keys, 'offence').count())
        rank = Window.partitionBy(*keys).orderBy(F.desc('count'), F.asc('offence'))
        top = (offence_counts.withColumn('rank', F.row_number().over(rank))
               .filter(F.col('rank') <= 3).groupBy(*keys)
               .agg(F.sort_array(F.collect_list(F.struct('rank', 'offence'))).alias('_top'))
               .withColumn('top_3_offences', F.expr('transform(_top, x -> x.offence)')).drop('_top'))
        # Complete grid: zero recorded incidents rather than omitting zero months.
        calendar = spark.createDataFrame([(y, m) for y in C.YEARS for m in C.MONTHS], ['year', 'month'])
        grid = df.select('neighbourhood').distinct().crossJoin(calendar)
        monthly = (grid.join(totals, keys, 'left').join(top, keys, 'left')
                   .fillna(0, subset=C.COUNTS)
                   .withColumn('top_3_offences', F.coalesce('top_3_offences', F.array().cast('array<string>')))
                   .select(*keys, *C.COUNTS, 'top_3_offences').cache())
        assert monthly.agg(F.sum('total_incidents')).first()[0] == n
        assert monthly.filter(F.col('total_incidents') != F.col('persons_count') +
                              F.col('property_count') + F.col('other_count')).count() == 0
        if C.MONTHLY.is_dir():
            C.MONTHLY.rmdir()

        monthly.toPandas().to_parquet(
            str(C.MONTHLY),
            engine="pyarrow",
            index=False
        )

        print("Monthly Parquet saved successfully")        
        stats = df.agg(
            F.countDistinct('neighbourhood'),
            F.min('incident_date').cast('string'),
            F.max('incident_date').cast('string')
        ).first()
        log += [f'Clean rows: {n}', f'Neighbourhoods: {stats[0]}',
                f'Actual offence date range: {stats[1]} to {stats[2]}',
                f'Monthly table rows: {monthly.count()}',
                'Mapping: PERSON/PERSONS -> persons; PROPERTY -> property; all else -> other.',
                'Source category frequencies:']
        for row in df.groupBy('nibrs_crime_against_category', 'category').count().orderBy('category', 'nibrs_crime_against_category').collect():
            log.append(str(row.asDict()))
        for name in ('incident_manifest.json', 'boundary_manifest.json'):
            if (C.DATA / name).exists():
                log.append((C.DATA / name).read_text())
        (C.OUTPUTS / 't1_summary.txt').write_text('\n'.join(log) + '\n', encoding='utf-8')
        print('\n'.join(log))
    finally:
        spark.stop()


if __name__ == '__main__':
    main()
