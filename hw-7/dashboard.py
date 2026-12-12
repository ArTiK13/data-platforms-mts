"""Create and check the dashboard through the local Superset API."""

import json
import os
import sys
from contextlib import closing
from datetime import datetime, timezone
from decimal import Decimal
from urllib.parse import quote

import psycopg2
import requests

USER = os.environ["HW7_USER"]
PASSWORD = os.environ["SUPERSET_PASSWORD"]
READER_PASSWORD = os.environ["WAREHOUSE_READER_PASSWORD"]
WAREHOUSE_URI = f"postgresql+psycopg2://taxi_reader:{quote(READER_PASSWORD, safe='')}@db:5432/warehouse"
DATABASE = "NYC Taxi"
JANUARY = "2024-01-01 : 2024-02-01"
CHARTS = (
    {
        "table": "daily",
        "name": "Поездки по дням в январе",
        "axis": "pickup_day",
        "metric": "trips",
        "label": "Поездки",
        "format": ",d",
        "description": "Даты начала поездок в январе 2024. В выборке есть данные за 1–3 января.",
        "time_range": JANUARY,
        "type": "echarts_timeseries_bar",
        "width": 12,
    },
    {
        "table": "by_borough",
        "name": "Сумма поездок по районам посадки",
        "axis": "borough",
        "metric": "revenue_usd",
        "label": "Сумма, USD",
        "format": "$.3s",
        "description": "Сумма total_amount по району посадки. Район взят из справочника Taxi Zones.",
        "type": "echarts_timeseries_bar",
        "width": 6,
    },
    {
        "table": "by_hour",
        "name": "Средняя сумма поездки по часам",
        "axis": "pickup_hour",
        "metric": "avg_total_amount",
        "label": "Средняя сумма, USD",
        "format": "$.2f",
        "description": "Среднее total_amount по часу посадки, с 0 до 23 по времени Нью-Йорка.",
        "type": "echarts_timeseries_line",
        "width": 6,
    },
)


class Superset:
    def __init__(self):
        self.session = requests.Session()
        self.base_url = "http://127.0.0.1:8088"
        login = self.call("POST", "security/login", {
            "provider": "db", "username": USER, "password": PASSWORD,
        })
        self.session.headers.update({
            "Authorization": f"Bearer {login['access_token']}",
            "Referer": self.base_url + "/",
        })
        csrf = self.call("GET", "security/csrf_token/")
        self.session.headers["X-CSRFToken"] = csrf["result"]

    def call(self, method, path, body=None):
        response = self.session.request(method, f"{self.base_url}/api/v1/{path}", json=body, timeout=60)
        if not response.ok:
            reason = response.text.replace(PASSWORD, "[redacted]").replace(READER_PASSWORD, "[redacted]")
            raise RuntimeError(f"{method} {path}: HTTP {response.status_code} {reason[:1000]}")
        return response.json()

    def find(self, resource, field, value):
        query = {"filters": [{"col": field, "opr": "eq", "value": value}]}
        matches = self.call("GET", f"{resource}/?q={quote(json.dumps(query))}")["result"]
        if len(matches) > 1:
            raise RuntimeError(f"Найдено несколько объектов {resource} с {field}={value!r}")
        return matches[0]["id"] if matches else None

    def save(self, resource, current_id, body):
        if current_id is None:
            return self.call("POST", f"{resource}/", body)["id"]
        self.call("PUT", f"{resource}/{current_id}", body)
        return current_id


def init_user():
    from superset.app import create_app

    app = create_app()
    with app.app_context():
        manager = app.appbuilder.sm
        if manager.find_user(username=USER) is None:
            user = manager.add_user(USER, USER, "Taxi", f"{USER}@localhost", manager.find_role("Admin"), PASSWORD)
            if user is None:
                raise RuntimeError(f"Не удалось создать пользователя {USER}")


def chart_definition(chart, dataset_id, chart_id):
    axis = chart["axis"]
    time_range = chart.get("time_range", "No filter")
    metric = {
        "expressionType": "SIMPLE",
        "column": {"column_name": chart["metric"]},
        "aggregate": "MAX" if chart["table"] == "by_hour" else "SUM",
        "label": chart["label"],
        "optionName": f"metric_{chart['metric']}",
    }
    by_borough = chart["table"] == "by_borough"
    orderby = [[metric, False]] if by_borough else [[axis, True]]
    filters = []
    if time_range != "No filter":
        filters.append({
            "clause": "WHERE",
            "subject": axis,
            "operator": "TEMPORAL_RANGE",
            "comparator": time_range,
            "expressionType": "SIMPLE",
        })
    form = {
        "datasource": f"{dataset_id}__table",
        "viz_type": chart["type"],
        "x_axis": axis,
        "x_axis_sort_asc": True,
        "x_axis_sort": chart["label"] if by_borough else axis,
        "x_axis_time_format": "%d.%m" if time_range == JANUARY else "smart_date",
        "orientation": "horizontal" if by_borough else "vertical",
        "metrics": [metric],
        "groupby": [],
        "adhoc_filters": filters,
        "time_range": time_range,
        "row_limit": 100,
        "show_legend": False,
        "rich_tooltip": True,
        "y_axis_format": chart["format"],
        "color_scheme": "supersetColors",
        "show_value": chart["table"] == "daily",
        "marker_enabled": True,
    }
    query_context = {
        "datasource": {"id": dataset_id, "type": "table"},
        "queries": [{
            "columns": [axis],
            "metrics": [metric],
            "filters": [],
            "orderby": orderby,
            "row_limit": 100,
            "time_range": time_range,
            "granularity": axis if time_range == JANUARY else None,
        }],
        "form_data": form,
        "result_format": "json",
        "result_type": "full",
    }
    if chart_id is not None:
        form["slice_id"] = chart_id
    return {
        "datasource_id": dataset_id,
        "datasource_type": "table",
        "slice_name": chart["name"],
        "description": chart["description"],
        "viz_type": chart["type"],
        "params": json.dumps(form),
        "query_context": json.dumps(query_context),
    }


def dashboard_layout(chart_ids):
    root, grid = "ROOT_ID", "GRID_ID"
    rows = (("ROW-DAILY", CHARTS[:1]), ("ROW-BREAKDOWN", CHARTS[1:]))
    layout = {
        "DASHBOARD_VERSION_KEY": "v2",
        root: {"id": root, "type": "ROOT", "children": [grid]},
        grid: {"id": grid, "type": "GRID", "children": [row for row, _ in rows], "parents": [root]},
        "HEADER_ID": {"id": "HEADER_ID", "type": "HEADER", "meta": {"text": USER}},
    }
    for row_id, charts in rows:
        children = []
        layout[row_id] = {
            "id": row_id, "type": "ROW", "parents": [root, grid], "children": children,
            "meta": {"background": "BACKGROUND_TRANSPARENT"},
        }
        for chart in charts:
            component = "CHART-" + chart["table"]
            children.append(component)
            layout[component] = {
                "id": component, "type": "CHART", "children": [], "parents": [root, grid, row_id],
                "meta": {
                    "chartId": chart_ids[chart["table"]],
                    "sliceName": chart["name"],
                    "width": chart["width"],
                    "height": 42,
                },
            }
    return layout


def create_dashboard(api):
    database_id = api.find("database", "database_name", DATABASE)
    database_id = api.save("database", database_id, {
        "database_name": DATABASE, "sqlalchemy_uri": WAREHOUSE_URI,
    })
    dashboard_id = api.find("dashboard", "slug", USER)
    if dashboard_id is None:
        dashboard_id = api.save("dashboard", None, {
            "dashboard_title": USER, "slug": USER, "published": True,
        })

    chart_ids = {}
    for chart in CHARTS:
        dataset_id = api.find("dataset", "table_name", chart["table"])
        if dataset_id is None:
            dataset_id = api.save("dataset", None, {
                "database": database_id, "schema": "taxi", "table_name": chart["table"],
            })
        chart_id = api.find("chart", "slice_name", chart["name"])
        body = chart_definition(chart, dataset_id, chart_id)
        chart_ids[chart["table"]] = api.save("chart", chart_id, body)

    api.save("dashboard", dashboard_id, {
        "dashboard_title": USER,
        "slug": USER,
        "published": True,
        "json_metadata": json.dumps({"positions": dashboard_layout(chart_ids)}),
    })


def verify_dashboard(api):
    dashboard_id = api.find("dashboard", "slug", USER)
    if dashboard_id is None:
        raise RuntimeError(f"Дашборд {USER} не найден")
    dashboard = api.call("GET", f"dashboard/{dashboard_id}")["result"]
    linked_charts = api.call("GET", f"dashboard/{dashboard_id}/charts")["result"]
    if dashboard["dashboard_title"] != USER or not dashboard["published"]:
        raise RuntimeError(f"Дашборд {USER} не опубликован или название отличается")
    chart_ids = {item["slice_name"]: item["id"] for item in linked_charts}
    if set(chart_ids) != {chart["name"] for chart in CHARTS}:
        raise RuntimeError(f"Состав графиков {USER} отличается: {list(chart_ids)}")

    reader_dsn = WAREHOUSE_URI.replace("postgresql+psycopg2://", "postgresql://")
    with closing(psycopg2.connect(reader_dsn)) as connection, connection.cursor() as cursor:
        for chart in CHARTS:
            chart_id = chart_ids[chart["name"]]
            result = api.call("GET", f"chart/{chart_id}/data/?force=true")["result"][0]
            axis = chart["axis"]
            is_daily = chart["table"] == "daily"
            where = " WHERE pickup_day >= '2024-01-01' AND pickup_day < '2024-02-01'" if is_daily else ""
            cursor.execute(f"SELECT {axis}, {chart['metric']} FROM taxi.{chart['table']}{where}")
            expected = sorted(cursor.fetchall())

            actual = []
            for row in result["data"]:
                key = row[axis]
                if is_daily:
                    # Superset serializes dates as UTC epoch milliseconds.
                    key = datetime.fromtimestamp(key / 1000, tz=timezone.utc).date()
                actual.append((key, Decimal(str(row[chart["label"]]))))
            if not expected or sorted(actual) != expected:
                raise RuntimeError(f"Данные графика {chart['name']!r} отличаются от PostgreSQL")
            print(f"{chart['name']}: число точек {len(actual)}, данные совпали с PostgreSQL")
    print(f"{USER}: опубликован, {len(linked_charts)} графика")


if __name__ == "__main__":
    command = sys.argv[1]
    if command == "init-user":
        init_user()
    elif command == "create":
        create_dashboard(Superset())
    elif command == "check":
        verify_dashboard(Superset())
    else:
        sys.exit("Использование: dashboard.py {init-user|create|check}")
