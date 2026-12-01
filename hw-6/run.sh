#!/usr/bin/env bash
set -euo pipefail

scp "$(dirname "${BASH_SOURCE[0]}")/load.sql" team08@171.22.73.82:hw6.sql

ssh team08@171.22.73.82 'bash -s' <<'SH'
set -euo pipefail
source /usr/cloudberry-db/cloudberry-env.sh

mkdir -p /srv/gpfdist/team08
cp /srv/gpfdist/taxi_small.csv /srv/gpfdist/team08/taxi_small.csv
awk 'END { print "CSV rows:", NR - 1 }' /srv/gpfdist/team08/taxi_small.csv

psql -X -w -h team-05-nn -U team08 -d idp -v ON_ERROR_STOP=1 -f ~/hw6.sql

rm /srv/gpfdist/team08/taxi_small.csv
SH
