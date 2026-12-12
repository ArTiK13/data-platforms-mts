import csv
import io
import os
import sys
from contextlib import closing
from pathlib import Path

import psycopg2
import pyarrow.parquet as pq

SAMPLE_SIZE = 100_000
TRIP_COLUMNS = (
    "tpep_pickup_datetime",
    "PULocationID",
    "trip_distance",
    "total_amount",
)


def load_trips(cursor, path):
    remaining = SAMPLE_SIZE
    for batch in pq.ParquetFile(path).iter_batches(
        batch_size=25_000, columns=TRIP_COLUMNS
    ):
        records = batch.slice(0, remaining).to_pydict()
        data = io.StringIO()
        csv.writer(data, lineterminator="\n").writerows(
            zip(*(records[column] for column in TRIP_COLUMNS))
        )
        data.seek(0)
        cursor.copy_expert(
            "COPY taxi.trips (pickup_at, pickup_zone_id, trip_distance, total_amount)"
            " FROM STDIN WITH (FORMAT CSV)",
            data,
        )

        remaining -= min(remaining, batch.num_rows)
        if remaining == 0:
            return

    raise ValueError(f"{path}: expected at least {SAMPLE_SIZE} trips")


def load_zones(cursor, path):
    data = io.StringIO()
    writer = csv.writer(data, lineterminator="\n")
    with path.open(encoding="utf-8-sig", newline="") as source:
        for zone in csv.DictReader(source):
            writer.writerow((zone["LocationID"], zone["Borough"], zone["Zone"]))

    data.seek(0)
    cursor.copy_expert(
        "COPY taxi.zones (location_id, borough, zone) FROM STDIN WITH (FORMAT CSV)",
        data,
    )
    if cursor.rowcount == 0:
        raise ValueError(f"{path}: no taxi zones")


def main(trips, zones):
    schema = Path(__file__).with_name("warehouse.sql").read_text(encoding="utf-8")
    with closing(psycopg2.connect(os.environ["WAREHOUSE_ADMIN_DSN"])) as connection:
        with connection, connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(708)")
            cursor.execute(schema)
            cursor.execute(
                "ALTER ROLE taxi_reader PASSWORD %s",
                (os.environ["WAREHOUSE_READER_PASSWORD"],),
            )
            cursor.execute("TRUNCATE taxi.trips, taxi.zones")
            load_trips(cursor, trips)
            load_zones(cursor, zones)
            cursor.execute("ANALYZE taxi.trips; ANALYZE taxi.zones")

    print(f"Loaded {SAMPLE_SIZE} trips and the taxi zone lookup")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("Usage: load.py TRIPS.parquet ZONES.csv")
    main(Path(sys.argv[1]), Path(sys.argv[2]))
