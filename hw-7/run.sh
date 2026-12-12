#!/usr/bin/env bash
set -euo pipefail

cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
export HW7_USER=${HW7_USER:-user08}
export HW7_PORT=${HW7_PORT:-8088}
if [[ ! $HW7_USER =~ ^user[a-z0-9_-]+$ ]]; then
    echo 'HW7_USER должен начинаться с user и содержать только строчные латинские буквы, цифры, _ или -.' >&2
    exit 2
fi

compose() {
    docker compose --env-file .local.env "$@"
}

checksum() {
    shasum -a 256 "$1" | cut -d ' ' -f 1
}

download() {
    local resource=$1 expected=$2 destination=".data/${1##*/}"
    local temporary="${destination}.part"
    if [[ -f $destination && $(checksum "$destination") == "$expected" ]]; then
        return
    fi
    curl -fsSL --retry 3 "https://d37ci6vzurychx.cloudfront.net/$resource" -o "$temporary"
    if [[ $(checksum "$temporary") != "$expected" ]]; then
        rm -f -- "$temporary"
        echo "Контрольная сумма изменилась: $resource" >&2
        return 1
    fi
    mv -- "$temporary" "$destination"
}

verify() {
    compose exec -T db psql -X -U warehouse -d warehouse -v ON_ERROR_STOP=1 -f /hw7/verify.sql
    compose exec -T -e HW7_USER superset python /hw7/dashboard.py check
}

case ${1:-up} in
    up)
        mkdir -p .data
        download trip-data/yellow_tripdata_2024-01.parquet c4d59da7bbc8abaeeeb1727947ee93d9891a71acb42854bd80db1571b2030510
        download misc/taxi_zone_lookup.csv 1a99e105092230f8620f301edcca7f80d3080642ff404d28ed957d3fa222c8ed

        if [[ ! -f .local.env ]]; then
            (
                umask 077
                for name in DB_ADMIN_PASSWORD WAREHOUSE_READER_PASSWORD SUPERSET_SECRET_KEY SUPERSET_PASSWORD; do
                    value=$(openssl rand -hex 32)
                    printf '%s=%s\n' "$name" "$value"
                done
            ) > .local.env.tmp
            mv -- .local.env.tmp .local.env
        fi

        compose up -d --wait db
        compose run --rm --no-deps -T superset python /hw7/load.py /data/yellow_tripdata_2024-01.parquet /data/taxi_zone_lookup.csv
        compose run --rm --no-deps -T superset superset db upgrade
        compose run --rm --no-deps -T superset superset init
        compose run --rm --no-deps -T superset python /hw7/dashboard.py init-user
        compose up -d superset
        for ((attempt = 0; attempt < 60; attempt++)); do
            if curl -fsS --max-time 2 "http://127.0.0.1:$HW7_PORT/health" >/dev/null 2>&1; then
                break
            fi
            sleep 2
        done
        curl -fsS --max-time 2 "http://127.0.0.1:$HW7_PORT/health" >/dev/null
        compose exec -T superset python /hw7/dashboard.py create
        verify
        printf '\nДашборд: http://127.0.0.1:%s/superset/dashboard/%s/\n' "$HW7_PORT" "$HW7_USER"
        printf 'Логин: %s. Пароль SUPERSET_PASSWORD лежит в hw-7/.local.env.\n' "$HW7_USER"
        ;;
    check)
        verify
        ;;
    down)
        compose down
        ;;
    *)
        echo 'Использование: bash hw-7/run.sh [up|check|down]' >&2
        exit 2
        ;;
esac
