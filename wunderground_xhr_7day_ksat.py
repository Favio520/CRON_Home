import json
import re
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd
import requests


METHOD_NAME = "app_state_json"
FORECAST_DAYS = 7
LOCATION_NAME = "San Antonio, TX"
BASE_URL = "https://www.wunderground.com/hourly/KSAT"
OUTPUT_COLUMNS = [
    "run_timestamp",
    "extraction_method",
    "source_url",
    "forecast_date",
    "day_offset",
    "row_index",
    "notes",
    "time",
    "conditions",
    "temp",
    "feels_like",
    "precip",
    "amount",
    "cloud_cover",
    "dew_point",
    "humidity",
    "wind",
    "pressure",
]
EXCLUDED_OUTPUT_COLUMNS = {
    "run_timestamp",
    "extraction_method",
    "source_url",
    "day_offset",
    "row_index",
    "notes",
}
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/135.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}
PROJECT_ROOT = Path(__file__).resolve().parent
TODAY_FOLDER = datetime.now().strftime("%Y%m%d")
DEFAULT_OUTPUT_DIR = PROJECT_ROOT / "Data_Preparation" / TODAY_FOLDER
APP_ROOT_STATE_PATTERN = re.compile(
    r"<script id=[\"']app-root-state[\"'][^>]*>(.*?)</script>",
    re.IGNORECASE | re.DOTALL,
)


def build_fetch_url(target: dict) -> str:
    return str(target["url"])


def build_output_path(method_name: str, filename: str) -> Path:
    del method_name
    DEFAULT_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    return DEFAULT_OUTPUT_DIR / filename


def empty_dataframe() -> pd.DataFrame:
    return pd.DataFrame(columns=OUTPUT_COLUMNS)


def extract_app_state_json(html: str) -> dict:
    match = APP_ROOT_STATE_PATTERN.search(html)
    if not match:
        raise ValueError("No se encontro el script app-root-state en el HTML.")
    return json.loads(match.group(1))


def find_hourly_bucket(payload: dict) -> dict:
    stack = [payload]
    while stack:
        current = stack.pop()
        if isinstance(current, dict):
            if "validTimeLocal" in current and "temperature" in current:
                return current
            stack.extend(current.values())
            continue
        if isinstance(current, list):
            stack.extend(current)

    raise ValueError("No se encontro el bloque de forecast horario en app-root-state.")


def format_hour_label(value: datetime) -> str:
    return value.strftime("%I:%M %p").lstrip("0")


def format_with_unit(
    value: object,
    unit: str,
    decimals: int | None = None,
    trim_trailing_zeroes: bool = False,
) -> str:
    if value is None or pd.isna(value):
        return ""

    number = float(value)
    if decimals is None:
        if number.is_integer():
            rendered = str(int(number))
        else:
            rendered = str(number)
    else:
        rendered = f"{number:.{decimals}f}"
        if trim_trailing_zeroes and "." in rendered:
            rendered = rendered.rstrip("0").rstrip(".")

    return f"{rendered} {unit}".strip()


def make_record(
    method_name: str,
    target: dict,
    row_index: int,
    values: dict,
    notes: str = "",
) -> dict:
    record = {column: "" for column in OUTPUT_COLUMNS}
    record.update(
        {
            "run_timestamp": datetime.now().isoformat(timespec="seconds"),
            "extraction_method": method_name,
            "source_url": target.get("url", ""),
            "forecast_date": target.get("forecast_date", ""),
            "day_offset": target.get("day_offset", ""),
            "row_index": row_index,
            "notes": notes,
        }
    )
    record.update(values)
    return record


def value_at(bucket: dict, key: str, index: int) -> object:
    values = bucket.get(key, [])
    if not isinstance(values, list) or index >= len(values):
        return None
    return values[index]


def build_targets(days: int = FORECAST_DAYS) -> list[dict]:
    start_date = datetime.now().date()
    targets = []

    for index in range(days):
        forecast_date = (start_date + timedelta(days=index)).strftime("%Y-%m-%d")
        url = BASE_URL
        if index > 0:
            url = f"{BASE_URL}/date/{forecast_date}"

        targets.append(
            {
                "forecast_date": forecast_date,
                "day_offset": index + 1,
                "url": url,
            }
        )

    return targets


def build_rows_from_bucket(bucket: dict, forecast_date: str) -> list[dict]:
    valid_times = bucket.get("validTimeLocal", [])
    rows = []

    for index, valid_time in enumerate(valid_times):
        dt = datetime.strptime(valid_time, "%Y-%m-%dT%H:%M:%S%z")
        if dt.strftime("%Y-%m-%d") != forecast_date:
            continue

        rows.append(
            {
                "row_index": len(rows) + 1,
                "values": {
                    "time": format_hour_label(dt),
                    "conditions": value_at(bucket, "wxPhraseLong", index) or "",
                    "temp": format_with_unit(value_at(bucket, "temperature", index), "F"),
                    "feels_like": format_with_unit(
                        value_at(bucket, "temperatureFeelsLike", index),
                        "F",
                    ),
                    "precip": format_with_unit(value_at(bucket, "precipChance", index), "%"),
                    "amount": format_with_unit(
                        value_at(bucket, "qpf", index),
                        "in",
                        decimals=2,
                        trim_trailing_zeroes=True,
                    ),
                    "cloud_cover": format_with_unit(value_at(bucket, "cloudCover", index), "%"),
                    "dew_point": format_with_unit(
                        value_at(bucket, "temperatureDewPoint", index),
                        "F",
                    ),
                    "humidity": format_with_unit(
                        value_at(bucket, "relativeHumidity", index),
                        "%",
                    ),
                    "wind": " ".join(
                        part
                        for part in [
                            format_with_unit(value_at(bucket, "windSpeed", index), "mph"),
                            value_at(bucket, "windDirectionCardinal", index) or "",
                        ]
                        if part
                    ),
                    "pressure": format_with_unit(
                        value_at(bucket, "pressureMeanSeaLevel", index),
                        "in",
                        decimals=2,
                    ),
                },
            }
        )

    return rows


def run() -> Path:
    session = requests.Session()
    records = []
    targets = build_targets()

    for target in targets:
        fetch_url = build_fetch_url(target)
        response = session.get(fetch_url, headers=HEADERS, timeout=60)
        response.raise_for_status()

        payload = extract_app_state_json(response.text)
        bucket = find_hourly_bucket(payload)
        bucket_rows = build_rows_from_bucket(bucket, target["forecast_date"])

        if not bucket_rows:
            records.append(
                make_record(
                    METHOD_NAME,
                    {**target, "url": fetch_url},
                    0,
                    {},
                    notes="Se encontro app-root-state, pero no hubo filas para la fecha solicitada.",
                )
            )
            continue

        for item in bucket_rows:
            records.append(
                make_record(
                    METHOD_NAME,
                    {**target, "url": fetch_url},
                    item["row_index"],
                    item["values"],
                )
            )

    export_columns = [
        column for column in OUTPUT_COLUMNS if column not in EXCLUDED_OUTPUT_COLUMNS
    ]
    df = pd.DataFrame(records, columns=OUTPUT_COLUMNS) if records else empty_dataframe()
    df = df.loc[:, export_columns]
    output_path = build_output_path(METHOD_NAME, "app_state_json_ksat_7day.csv")
    df.to_csv(output_path, index=False, encoding="utf-8")

    print(f"Ubicacion: {LOCATION_NAME}")
    print(f"Archivo generado: {output_path}")
    print(f"Dias generados: {FORECAST_DAYS}")
    print(f"Filas generadas: {len(df)}")
    print(df.head(12).to_string(index=False))
    return output_path


if __name__ == "__main__":
    run()
