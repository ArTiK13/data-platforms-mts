SELECT current_user, current_database();

CREATE EXTERNAL TABLE team08.team08_ext (
    pickup_day       DATE,
    pickup_zone_id   INTEGER,
    passenger_count  NUMERIC,
    trip_distance    NUMERIC,
    amount_cents     BIGINT,
    vendor_id        INTEGER,
    pickup_at        TIMESTAMP,
    dropoff_at       TIMESTAMP
)
LOCATION ('gpfdist://team-05-en:8081/team08/taxi_small.csv')
FORMAT 'CSV' (HEADER);

SELECT COUNT(*) AS external_rows
FROM team08.team08_ext;

CREATE TABLE team08.team08_taxi (
    LIKE team08.team08_ext
)
DISTRIBUTED BY (pickup_at);

INSERT INTO team08.team08_taxi
SELECT * FROM team08.team08_ext;

SELECT COUNT(*) AS loaded_rows
FROM team08.team08_taxi;

SELECT gp_segment_id, COUNT(*)
FROM team08.team08_taxi
GROUP BY gp_segment_id
ORDER BY gp_segment_id;

SELECT EXTRACT(HOUR FROM pickup_at)::INTEGER AS pickup_hour,
       COUNT(*) AS trips,
       ROUND(AVG(amount_cents) / 100.0, 2) AS avg_fare_usd
FROM team08.team08_taxi
GROUP BY EXTRACT(HOUR FROM pickup_at)
ORDER BY pickup_hour;

SELECT z.borough,
       COUNT(*) AS trips,
       ROUND(SUM(t.amount_cents) / 100.0, 2) AS revenue_usd,
       ROUND(AVG(t.trip_distance), 2) AS avg_distance
FROM team08.team08_taxi AS t
JOIN public.taxi_zones AS z ON t.pickup_zone_id = z.location_id
GROUP BY z.borough
ORDER BY revenue_usd DESC;

CREATE TABLE team08.team08_daily AS
SELECT pickup_day,
       COUNT(*) AS trips,
       ROUND(SUM(amount_cents) / 100.0, 2) AS revenue_usd,
       ROUND(AVG(trip_distance), 2) AS avg_distance
FROM team08.team08_taxi
GROUP BY pickup_day
DISTRIBUTED BY (pickup_day);

SELECT *
FROM team08.team08_daily
ORDER BY pickup_day;

ANALYZE team08.team08_taxi;
ANALYZE team08.team08_daily;

DROP EXTERNAL TABLE team08.team08_ext;
