CREATE SCHEMA IF NOT EXISTS taxi;

CREATE TABLE IF NOT EXISTS taxi.trips (
    pickup_at TIMESTAMP NOT NULL,
    pickup_zone_id INTEGER NOT NULL,
    trip_distance NUMERIC(12, 3) NOT NULL,
    total_amount NUMERIC(14, 2) NOT NULL
);

CREATE TABLE IF NOT EXISTS taxi.zones (
    location_id INTEGER PRIMARY KEY,
    borough TEXT NOT NULL,
    zone TEXT NOT NULL
);

CREATE OR REPLACE VIEW taxi.daily AS
SELECT pickup_at::date AS pickup_day,
       count(*) AS trips,
       sum(total_amount) AS revenue_usd,
       avg(trip_distance) AS avg_distance
FROM taxi.trips
GROUP BY 1;

CREATE OR REPLACE VIEW taxi.by_borough AS
SELECT coalesce(z.borough, 'Unmatched') AS borough,
       count(*) AS trips,
       sum(t.total_amount) AS revenue_usd
FROM taxi.trips AS t
LEFT JOIN taxi.zones AS z ON z.location_id = t.pickup_zone_id
GROUP BY 1;

CREATE OR REPLACE VIEW taxi.by_hour AS
SELECT extract(hour FROM pickup_at)::integer AS pickup_hour,
       count(*) AS trips,
       round(avg(total_amount), 2) AS avg_total_amount
FROM taxi.trips
GROUP BY 1;

DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'taxi_reader') THEN
        CREATE ROLE taxi_reader LOGIN;
    END IF;
END
$$;

GRANT USAGE ON SCHEMA taxi TO taxi_reader;
GRANT SELECT ON taxi.daily, taxi.by_borough, taxi.by_hour TO taxi_reader;
