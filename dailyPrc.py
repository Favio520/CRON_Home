import json
from datetime import datetime
from pathlib import Path

import pandas as pd
import requests


URL = "https://www.ercot.com/api/1/services/read/dashboards/daily-prc.json"
HEADERS = {
    "User-Agent": "mi-pipeline/1.0",
}


def ensure_output_dir() -> Path:
    today_folder = datetime.now().strftime("%Y%m%d")
    out_dir = Path("output") / today_folder
    out_dir.mkdir(parents=True, exist_ok=True)
    return out_dir


def fetch_daily_prc() -> dict:
    response = requests.get(URL, headers=HEADERS, timeout=30)
    response.raise_for_status()
    return response.json()


def save_raw_json(data: dict, out_dir: Path) -> None:
    raw_path = out_dir / "daily-prc.json"
    with open(raw_path, "w", encoding="utf-8") as file:
        json.dump(data, file, indent=2)
    print(f"JSON guardado en {raw_path}")


def export_current_condition(data: dict, out_dir: Path) -> None:
    current_condition = data.get("current_condition", {})
    if not current_condition:
        print("No se encontro current_condition en la respuesta.")
        return

    current_df = pd.DataFrame([current_condition]).rename(
        columns={
            "datetime": "Epoch",
            "title": "Condition Title",
            "state": "State",
            "condition_note": "Condition Note",
            "eea_level": "EEA Level",
            "energy_level_value": "Energy Level Value",
            "prc_value": "PRC Value",
            "index": "Index",
        }
    )

    ordered_columns = [
        "Epoch",
        "Condition Title",
        "State",
        "Condition Note",
        "EEA Level",
        "Energy Level Value",
        "PRC Value",
        "Index",
    ]
    current_df = current_df[ordered_columns]

    current_path = out_dir / "grid-conditions-current.csv"
    current_df.to_csv(current_path, index=False)
    print(f"CSV exportado: {current_path}")


def export_prc_series(data: dict, out_dir: Path) -> None:
    series = data.get("data", [])
    if not series:
        print("No se encontro data en la respuesta.")
        return

    series_df = pd.DataFrame(series).rename(
        columns={
            "timestamp": "DateTime",
            "prc": "Daily PRC",
        }
    )

    ordered_columns = ["DateTime", "Daily PRC"]
    series_df = series_df[ordered_columns]

    series_path = out_dir / "grid-conditions.csv"
    series_df.to_csv(series_path, index=False)
    print(f"CSV exportado: {series_path}")


def main() -> None:
    out_dir = ensure_output_dir()
    data = fetch_daily_prc()

    print("\nClaves principales:")
    for key, value in data.items():
        print(f"- {key}: {type(value).__name__}")

    save_raw_json(data, out_dir)
    export_current_condition(data, out_dir)
    export_prc_series(data, out_dir)


if __name__ == "__main__":
    main()
