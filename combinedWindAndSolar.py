import csv
import json
from datetime import datetime
from pathlib import Path

import pandas as pd
import requests


URL = "https://www.ercot.com/api/1/services/read/dashboards/combine-wind-solar.json"
HEADERS = {
    "User-Agent": "mi-pipeline/1.0",
}


def ensure_output_dir() -> Path:
    today_folder = datetime.now().strftime("%Y%m%d")
    out_dir = Path("output") / today_folder
    out_dir.mkdir(parents=True, exist_ok=True)
    return out_dir


def fetch_combined_wind_and_solar() -> dict:
    response = requests.get(URL, headers=HEADERS, timeout=30)
    response.raise_for_status()
    return response.json()


def save_raw_json(data: dict, out_dir: Path) -> None:
    raw_path = out_dir / "combined-wind-and-solar.json"
    with open(raw_path, "w", encoding="utf-8") as file:
        json.dump(data, file, indent=2)
    print(f"JSON guardado en {raw_path}")


def load_day_rows(data: dict, day_key: str) -> list[dict]:
    day_section = data.get(day_key, {})
    day_data = day_section.get("data", {})

    if isinstance(day_data, dict):
        rows = list(day_data.values())
    elif isinstance(day_data, list):
        rows = day_data
    else:
        rows = []

    return sorted(rows, key=lambda row: row.get("epoch", 0))


def normalize_timestamp(value: str | None) -> str | None:
    if not value:
        return None

    timestamp_text = str(value)[:19]
    timestamp = pd.to_datetime(timestamp_text, errors="coerce")
    if pd.isna(timestamp):
        return None

    return timestamp.strftime("%Y-%m-%d %H:%M:%S")


def numeric(value):
    if value in ("", None):
        return pd.NA
    return pd.to_numeric(value, errors="coerce")


def finalize_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    for column in df.columns:
        if column == "DateTime":
            continue
        df[column] = pd.to_numeric(df[column], errors="coerce").astype("Int64")
    return df


def build_current_day_metric_df(rows: list[dict], metric_name: str) -> pd.DataFrame:
    metric_config = {
        "COP-HSL": {
            "wind_now": "copHslWind",
            "solar_now": "copHslSolar",
            "wind_day_ahead": "copHslWindDayAhead",
            "solar_day_ahead": "copHslSolarDayAhead",
            "label_now": "COP HSL",
        },
        "short-term-power-forecast": {
            "wind_now": "stwpf",
            "solar_now": "stppf",
            "wind_day_ahead": "stwpfDayAhead",
            "solar_day_ahead": "stppfDayAhead",
            "label_now": "STPF",
        },
        "resource-power-potential": {
            "wind_now": "wgrpp",
            "solar_now": "pvgrpp",
            "wind_day_ahead": "wgrppDayAhead",
            "solar_day_ahead": "pvgrppDayAhead",
            "label_now": "RPP",
        },
    }[metric_name]

    output_rows: list[dict] = []
    for row in rows:
        wind_gen = numeric(row.get("actualWind"))
        solar_gen = numeric(row.get("actualSolar"))
        output_rows.append(
            {
                "DateTime": normalize_timestamp(row.get("timestamp")),
                "Wind Gen Hourly Avg": wind_gen,
                "Solar Gen Hourly Avg": solar_gen,
                "Combined Gen Hourly Avg": wind_gen + solar_gen
                if pd.notna(wind_gen) and pd.notna(solar_gen)
                else pd.NA,
                f"Wind {metric_config['label_now']}": numeric(row.get(metric_config["wind_now"])),
                f"Solar {metric_config['label_now']}": numeric(row.get(metric_config["solar_now"])),
                f"Combined {metric_config['label_now']}": (
                    numeric(row.get(metric_config["wind_now"]))
                    + numeric(row.get(metric_config["solar_now"]))
                    if pd.notna(numeric(row.get(metric_config["wind_now"])))
                    and pd.notna(numeric(row.get(metric_config["solar_now"])))
                    else pd.NA
                ),
                f"Wind Day-Ahead {metric_config['label_now']}": numeric(
                    row.get(metric_config["wind_day_ahead"])
                ),
                f"Solar Day-Ahead {metric_config['label_now']}": numeric(
                    row.get(metric_config["solar_day_ahead"])
                ),
                f"Combined Day-Ahead {metric_config['label_now']}": (
                    numeric(row.get(metric_config["wind_day_ahead"]))
                    + numeric(row.get(metric_config["solar_day_ahead"]))
                    if pd.notna(numeric(row.get(metric_config["wind_day_ahead"])))
                    and pd.notna(numeric(row.get(metric_config["solar_day_ahead"])))
                    else pd.NA
                ),
            }
        )

    return finalize_dataframe(pd.DataFrame(output_rows))


def build_next_day_metric_df(rows: list[dict], metric_name: str) -> pd.DataFrame:
    metric_config = {
        "COP-HSL": {
            "wind_now": "copHslWind",
            "solar_now": "copHslSolar",
            "label_now": "COP HSL",
        },
        "short-term-power-forecast": {
            "wind_now": "stwpf",
            "solar_now": "stppf",
            "label_now": "STPF",
        },
        "resource-power-potential": {
            "wind_now": "wgrpp",
            "solar_now": "pvgrpp",
            "label_now": "RPP",
        },
    }[metric_name]

    output_rows: list[dict] = []
    for row in rows:
        wind_value = numeric(row.get(metric_config["wind_now"]))
        solar_value = numeric(row.get(metric_config["solar_now"]))
        output_rows.append(
            {
                "DateTime": normalize_timestamp(row.get("timestamp")),
                f"Wind {metric_config['label_now']}": wind_value,
                f"Solar {metric_config['label_now']}": solar_value,
                f"Combined {metric_config['label_now']}": (
                    wind_value + solar_value
                    if pd.notna(wind_value) and pd.notna(solar_value)
                    else pd.NA
                ),
            }
        )

    return finalize_dataframe(pd.DataFrame(output_rows))


def export_day_metric(data: dict, out_dir: Path, day_key: str, metric_name: str) -> None:
    rows = load_day_rows(data, day_key)
    if not rows:
        print(f"No se encontro informacion para {day_key} / {metric_name}.")
        return

    if day_key == "currentDay":
        df = build_current_day_metric_df(rows, metric_name)
        file_name = f"combined-wind-and-solar_current-day_{metric_name}.csv"
    else:
        df = build_next_day_metric_df(rows, metric_name)
        file_name = f"combined-wind-and-solar_next-day_{metric_name}.csv"

    output_path = out_dir / file_name
    df.to_csv(output_path, index=False, sep=";", quoting=csv.QUOTE_NONNUMERIC)
    print(f"CSV exportado: {output_path}")


def main() -> None:
    out_dir = ensure_output_dir()
    data = fetch_combined_wind_and_solar()

    print("\nClaves principales:")
    for key, value in data.items():
        print(f"- {key}: {type(value).__name__}")

    save_raw_json(data, out_dir)

    metric_names = [
        "COP-HSL",
        "resource-power-potential",
        "short-term-power-forecast",
    ]

    for metric_name in metric_names:
        export_day_metric(data, out_dir, "currentDay", metric_name)
        export_day_metric(data, out_dir, "nextDay", metric_name)


if __name__ == "__main__":
    main()
