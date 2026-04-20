from datetime import datetime
from pathlib import Path

import pandas as pd
import requests


URL = "https://www.ercot.com/api/1/services/read/dashboards/energy-storage-resources.json"
HEADERS = {
    "User-Agent": "mi-pipeline/1.0",
}
OUTPUT_FILENAME = "Energy Storage Resources Previous Day.csv"


def ensure_output_dir(base_dir: Path | None = None) -> Path:
    root_dir = base_dir or Path(__file__).resolve().parent
    today_folder = datetime.now().strftime("%Y%m%d")
    out_dir = root_dir / "Data_Preparation" / today_folder
    out_dir.mkdir(parents=True, exist_ok=True)
    return out_dir


def fetch_energy_storage_resources() -> dict:
    response = requests.get(URL, headers=HEADERS, timeout=30)
    response.raise_for_status()
    return response.json()


def flatten_day_series(day_data: list[dict]) -> pd.DataFrame:
    rows: list[dict] = []

    for point in day_data:
        timestamp = point.get("timestamp")
        if not timestamp:
            continue

        rows.append(
            {
                "DateTime": timestamp,
                "ESR Discharging": point.get("totalDischarging"),
                "ESR Charging": point.get("totalCharging"),
                "Net Output": point.get("netOutput"),
            }
        )

    if not rows:
        return pd.DataFrame(
            columns=["DateTime", "ESR Discharging", "ESR Charging", "Net Output"]
        )

    df = pd.DataFrame(rows)
    df["DateTime"] = pd.to_datetime(df["DateTime"], errors="coerce")
    df = df.sort_values("DateTime").reset_index(drop=True)

    numeric_columns = ["ESR Discharging", "ESR Charging", "Net Output"]
    df[numeric_columns] = df[numeric_columns].apply(pd.to_numeric, errors="coerce").round(3)
    df["DateTime"] = df["DateTime"].dt.strftime("%Y-%m-%d %H:%M:%S")
    return df[["DateTime", "ESR Discharging", "ESR Charging", "Net Output"]]


def build_previous_day_dataframe(data: dict) -> pd.DataFrame:
    previous_day = data.get("previousDay", {})
    day_data = previous_day.get("data", [])
    if not day_data:
        raise ValueError("No se encontro informacion para previousDay.")

    return flatten_day_series(day_data)


def export_previous_day_csv(base_dir: Path | None = None) -> Path:
    out_dir = ensure_output_dir(base_dir=base_dir)
    data = fetch_energy_storage_resources()
    day_df = build_previous_day_dataframe(data)

    output_path = out_dir / OUTPUT_FILENAME
    day_df.to_csv(output_path, index=False)
    return output_path


def main() -> None:
    output_path = export_previous_day_csv()
    print(f"CSV exportado: {output_path}")


if __name__ == "__main__":
    main()
