import json
from datetime import datetime
from pathlib import Path

import pandas as pd
import requests


URL = "https://www.ercot.com/api/1/services/read/dashboards/system-wide-demand.json"
HEADERS = {
    "User-Agent": "mi-pipeline/1.0",
}

CURRENT_DAY_COLUMNS = [
    ("timestamp", "DateTime"),
    ("hourEnding", "Hour Ending"),
    ("dstFlag", "DST Flag"),
    ("currentLoadForecast", "Current Forecast"),
    ("dayAheadForecast", "Day-Ahead Forecast"),
    ("systemLoad", "Actual Hourly Average"),
    ("currentDayHsl", "Current Day HSL"),
    ("dayAheadHsl", "Day-Ahead HSL"),
]

DAY_AHEAD_COLUMNS = [
    ("timestamp", "DateTime"),
    ("hourEnding", "Hour Ending"),
    ("dstFlag", "DST Flag"),
    ("currentLoadForecast", "Current Forecast"),
]


def ensure_output_dir() -> Path:
    today_folder = datetime.now().strftime("%Y%m%d")
    out_dir = Path("output") / today_folder
    out_dir.mkdir(parents=True, exist_ok=True)
    return out_dir


def fetch_system_wide_demand() -> dict:
    response = requests.get(URL, headers=HEADERS, timeout=30)
    response.raise_for_status()
    return response.json()


def save_raw_json(data: dict, out_dir: Path) -> None:
    raw_path = out_dir / "system-wide-demand.json"
    with open(raw_path, "w", encoding="utf-8") as file:
        json.dump(data, file, indent=2)
    print(f"JSON guardado en {raw_path}")


def build_output_frame(rows: list[dict], column_mapping: list[tuple[str, str]]) -> pd.DataFrame:
    output_columns = [target for _, target in column_mapping]

    if not rows:
        return pd.DataFrame(columns=output_columns)

    df = pd.DataFrame(rows)

    if "timestamp" in df.columns:
        df["DateTime"] = pd.to_datetime(df["timestamp"], errors="coerce").dt.strftime("%Y-%m-%d %H:%M:%S")

    for source_column, target_column in column_mapping:
        if source_column == "timestamp":
            continue

        if source_column in ("dstFlag",):
            df[target_column] = df[source_column]
        else:
            df[target_column] = pd.to_numeric(df[source_column], errors="coerce")

    return df[output_columns].sort_values(by="DateTime", na_position="last")


def export_csv(data: dict, out_dir: Path, section_key: str, file_name: str, column_mapping: list[tuple[str, str]]) -> None:
    rows = data.get(section_key, {}).get("data", [])
    if not rows:
        print(f"No se encontro informacion en {section_key}.")
        return

    df = build_output_frame(rows, column_mapping)
    output_path = out_dir / file_name
    df.to_csv(output_path, index=False)
    print(f"CSV exportado: {output_path}")


def main() -> None:
    out_dir = ensure_output_dir()
    data = fetch_system_wide_demand()

    print("\nClaves principales:")
    for key, value in data.items():
        print(f"- {key}: {type(value).__name__}")

    save_raw_json(data, out_dir)
    export_csv(data, out_dir, "previousDay", "system-wide-demand_previous-day.csv", CURRENT_DAY_COLUMNS)
    export_csv(data, out_dir, "currentDay", "system-wide-demand_current-day.csv", CURRENT_DAY_COLUMNS)
    export_csv(data, out_dir, "nextDay", "system-wide-demand_day-ahead.csv", DAY_AHEAD_COLUMNS)


if __name__ == "__main__":
    main()
