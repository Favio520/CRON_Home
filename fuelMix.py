import json
from datetime import datetime
from pathlib import Path

import pandas as pd
import requests


URL = "https://www.ercot.com/api/1/services/read/dashboards/fuel-mix.json"
HEADERS = {
    "User-Agent": "mi-pipeline/1.0",
}
PREFERRED_FUEL_ORDER = [
    "Solar",
    "Wind",
    "Hydro",
    "Power Storage",
    "Other",
    "Natural Gas",
    "Coal and Lignite",
    "Nuclear",
]


def ensure_output_dir() -> Path:
    today_folder = datetime.now().strftime("%Y%m%d")
    out_dir = Path("output") / today_folder
    out_dir.mkdir(parents=True, exist_ok=True)
    return out_dir


def fetch_fuel_mix() -> dict:
    response = requests.get(URL, headers=HEADERS, timeout=30)
    response.raise_for_status()
    return response.json()


def save_raw_json(data: dict, out_dir: Path) -> None:
    raw_path = out_dir / "fuel-mix.json"
    with open(raw_path, "w", encoding="utf-8") as file:
        json.dump(data, file, indent=2)
    print(f"JSON guardado en {raw_path}")


def flatten_day_series(day_series: dict, fuel_types: list[str]) -> pd.DataFrame:
    rows: list[dict] = []

    for timestamp, generation_by_type in day_series.items():
        row = {"DateTime": timestamp}
        for fuel_type in fuel_types:
            row[fuel_type] = generation_by_type.get(fuel_type, {}).get("gen")
        rows.append(row)

    if not rows:
        return pd.DataFrame(columns=["DateTime", *fuel_types])

    df = pd.DataFrame(rows)
    df["DateTime"] = pd.to_datetime(df["DateTime"], errors="coerce")
    df = df.sort_values("DateTime").reset_index(drop=True)
    numeric_columns = [fuel_type for fuel_type in fuel_types if fuel_type in df.columns]
    df[numeric_columns] = df[numeric_columns].round(1)
    df["DateTime"] = df["DateTime"].dt.strftime("%Y-%m-%d %H:%M:%S")
    return df[["DateTime", *fuel_types]]


def export_day(data: dict, out_dir: Path, day_key: str, output_name: str, fuel_types: list[str]) -> None:
    series_by_day = data.get("data", {})
    day_series = series_by_day.get(day_key, {})
    if not day_series:
        print(f"No se encontro informacion para {day_key}.")
        return

    day_df = flatten_day_series(day_series, fuel_types)
    output_path = out_dir / output_name
    day_df.to_csv(output_path, index=False)
    print(f"CSV exportado: {output_path}")


def export_monthly_capacity(data: dict, out_dir: Path, fuel_types: list[str]) -> None:
    monthly_capacity = data.get("monthlyCapacity", {})
    if not monthly_capacity:
        print("No se encontro monthlyCapacity en la respuesta.")
        return

    capacity_df = pd.DataFrame(
        [
            {
                "Fuel Type": fuel_type,
                "Monthly Capacity": monthly_capacity.get(fuel_type),
            }
            for fuel_type in fuel_types
        ]
    )
    capacity_df["Monthly Capacity"] = pd.to_numeric(
        capacity_df["Monthly Capacity"], errors="coerce"
    ).round(1)

    output_path = out_dir / "fuel-mix_monthly-capacity.csv"
    capacity_df.to_csv(output_path, index=False)
    print(f"CSV exportado: {output_path}")


def order_fuel_types(fuel_types: list[str]) -> list[str]:
    ordered = [fuel_type for fuel_type in PREFERRED_FUEL_ORDER if fuel_type in fuel_types]
    remaining = [fuel_type for fuel_type in fuel_types if fuel_type not in ordered]
    return [*ordered, *remaining]


def main() -> None:
    out_dir = ensure_output_dir()
    data = fetch_fuel_mix()

    print("\nClaves principales:")
    for key, value in data.items():
        print(f"- {key}: {type(value).__name__}")

    save_raw_json(data, out_dir)

    fuel_types = data.get("types", [])
    if not fuel_types:
        print("No se encontro la lista de combustibles en types.")
        return
    fuel_types = order_fuel_types(fuel_types)

    available_days = sorted(data.get("data", {}).keys())
    if len(available_days) < 2:
        print(f"No hay suficientes dias para exportar previous/current: {available_days}")
        return

    previous_day, current_day = available_days[-2], available_days[-1]
    export_day(data, out_dir, previous_day, "fuel-mix_previous-day.csv", fuel_types)
    export_day(data, out_dir, current_day, "fuel-mix_current-day.csv", fuel_types)
    export_monthly_capacity(data, out_dir, fuel_types)


if __name__ == "__main__":
    main()
