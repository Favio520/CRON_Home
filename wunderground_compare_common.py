import json
import re
from datetime import datetime
from pathlib import Path

import pandas as pd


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
