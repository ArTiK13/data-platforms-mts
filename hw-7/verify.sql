\set ON_ERROR_STOP on

DO $$
DECLARE
    source_trips bigint;
    source_revenue numeric;
BEGIN
    SELECT count(*), sum(total_amount)
    INTO source_trips, source_revenue
    FROM taxi.trips;

    IF source_trips <> 100000 THEN
        RAISE EXCEPTION 'Expected 100000 trips, loaded %', source_trips;
    END IF;
    IF (SELECT count(*) FROM taxi.zones) <> 265 THEN
        RAISE EXCEPTION 'Expected 265 taxi zones';
    END IF;
    IF EXISTS (
        SELECT FROM taxi.trips AS t
        LEFT JOIN taxi.zones AS z ON z.location_id = t.pickup_zone_id
        WHERE z.location_id IS NULL
    ) THEN
        RAISE EXCEPTION 'Trips contain a pickup_zone_id missing from the taxi zone lookup';
    END IF;

    IF (SELECT sum(trips) FROM taxi.daily) IS DISTINCT FROM source_trips
       OR (SELECT sum(trips) FROM taxi.by_borough) IS DISTINCT FROM source_trips
       OR (SELECT sum(trips) FROM taxi.by_hour) IS DISTINCT FROM source_trips
       OR (SELECT sum(revenue_usd) FROM taxi.daily) IS DISTINCT FROM source_revenue
       OR (SELECT sum(revenue_usd) FROM taxi.by_borough) IS DISTINCT FROM source_revenue THEN
        RAISE EXCEPTION 'Dashboard totals do not match taxi.trips';
    END IF;
END
$$;

SELECT count(*) AS trips,
       sum(total_amount) AS total_amount_usd,
       min(pickup_at) AS first_pickup,
       max(pickup_at) AS last_pickup,
       count(*) FILTER (
           WHERE pickup_at < '2024-01-01' OR pickup_at >= '2024-02-01'
       ) AS pickups_outside_january
FROM taxi.trips;

SELECT count(*) AS taxi_zones,
       pg_total_relation_size('taxi.trips') AS trips_bytes,
       pg_total_relation_size('taxi.zones') AS zones_bytes
FROM taxi.zones;

SELECT pickup_day, trips, revenue_usd, round(avg_distance, 2) AS avg_distance_mi
FROM taxi.daily
ORDER BY pickup_day;

SELECT borough, trips, revenue_usd
FROM taxi.by_borough
ORDER BY trips DESC, borough;

SELECT pickup_hour, trips, round(avg_total_amount, 2) AS avg_total_amount_usd
FROM taxi.by_hour
ORDER BY trips DESC, pickup_hour
LIMIT 3;
