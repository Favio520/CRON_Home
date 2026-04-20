from datetime import datetime
from pathlib import Path

import pandas as pd
import requests


URL = "https://www.ercot.com/api/1/services/read/dashboards/generation-outages.json"
HEADERS = {
    "User-Agent": "mi-pipeline/1.0",
}
RESOURCE_TYPE_COLUMNS = [
    "DateTime",
    "Total Outages",
    "Total Dispatchable Outages",
    "Total Renewable Outages",
    "Planned Dispatchable Outages",
    "Forced Dispatchable Outages",
    "Planned Renewable Outages",
    "Forced Renewable Outages",
]


def ensure_output_dir() -> Path:
    today_folder = datetime.now().strftime("%Y%m%d")
    out_dir = Path("Data_Preparation") / today_folder
    out_dir.mkdir(parents=True, exist_ok=True)
    return out_dir


def fetch_generation_outages() -> dict:
    response = requests.get(URL, headers=HEADERS, timeout=30)
    response.raise_for_status()
    return response.json()


def flatten_outages(series: dict, outage_type: str, section_name: str) -> pd.DataFrame:
    rows: list[dict] = []

    for point in series.values():
        outage_values = point.get(outage_type, {})
        delivery_time = point.get("deliveryTime")
        if not delivery_time:
            continue

        rows.append(
            {
                "DateTime": delivery_time,
                "Total Outages": outage_values.get("total"),
                "Planned Outages": outage_values.get("planned"),
                "Forced Outages": outage_values.get("unplanned"),
                "Fuel Type": outage_type,
                "Section": section_name,
            }
        )

    if not rows:
        return pd.DataFrame(
            columns=[
                "DateTime",
                "Total Outages",
                "Planned Outages",
                "Forced Outages",
                "Fuel Type",
                "Section",
            ]
        )

    df = pd.DataFrame(rows)
    df["DateTime"] = pd.to_datetime(df["DateTime"], errors="coerce")
    df = df.sort_values("DateTime").reset_index(drop=True)
    return df


def export_previous_series(data: dict, out_dir: Path) -> None:
    previous_df = flatten_outages(data.get("previous", {}), "Combined", "previous")
    if previous_df.empty:
        print("No se encontro informacion Combined en previous.")
        return

    previous_df["DateTime"] = previous_df["DateTime"].dt.strftime("%Y-%m-%d %H:%M:%S")

    previous_path = out_dir / "generation-outages_previous-6day_total-outages.csv"
    previous_df[["DateTime", "Total Outages", "Planned Outages", "Forced Outages"]].to_csv(
        previous_path, index=False
    )
    print(f"CSV exportado: {previous_path}")

    current_path = out_dir / "generation-outages-current.csv"
    current_df = flatten_outages(data.get("current", {}), "Combined", "current")
    current_df["DateTime"] = current_df["DateTime"].dt.strftime("%Y-%m-%d %H:%M:%S")
    current_rows = current_df[["DateTime", "Total Outages", "Planned Outages", "Forced Outages"]]
    current_rows.to_csv(current_path, index=False)
    print(f"CSV exportado: {current_path}")


def build_resource_type_df(series: dict) -> pd.DataFrame:
    rows: list[dict] = []

    for point in series.values():
        delivery_time = point.get("deliveryTime")
        combined = point.get("Combined", {})
        dispatchable = point.get("Dispatchable", {})
        renewable = point.get("Renewable", {})

        if not delivery_time:
            continue

        rows.append(
            {
                "DateTime": delivery_time,
                "Total Outages": combined.get("total"),
                "Total Dispatchable Outages": dispatchable.get("total"),
                "Total Renewable Outages": renewable.get("total"),
                "Planned Dispatchable Outages": dispatchable.get("planned"),
                "Forced Dispatchable Outages": dispatchable.get("unplanned"),
                "Planned Renewable Outages": renewable.get("planned"),
                "Forced Renewable Outages": renewable.get("unplanned"),
            }
        )

    if not rows:
        return pd.DataFrame(columns=RESOURCE_TYPE_COLUMNS)

    types_df = pd.DataFrame(rows)
    missing_columns = [column for column in RESOURCE_TYPE_COLUMNS if column not in types_df.columns]
    if missing_columns:
        print(f"Faltan columnas esperadas en la exportacion: {missing_columns}")

    types_df["DateTime"] = pd.to_datetime(types_df["DateTime"], errors="coerce")
    types_df = types_df.sort_values("DateTime").reset_index(drop=True)
    types_df["DateTime"] = types_df["DateTime"].dt.strftime("%Y-%m-%d %H:%M:%S")
    return types_df[RESOURCE_TYPE_COLUMNS]


def export_resource_type_series(
    data: dict,
    out_dir: Path,
    series_name: str,
    file_name: str,
) -> None:
    types_df = build_resource_type_df(data.get(series_name, {}))

    if types_df.empty:
        print(f"No se encontraron series {series_name} por tipo de generacion.")
        return

    types_path = out_dir / file_name
    types_df.to_csv(types_path, index=False)
    print(f"CSV exportado: {types_path}")


def export_by_type_series(data: dict, out_dir: Path) -> None:
    export_resource_type_series(
        data,
        out_dir,
        "previous",
        "generation-outages_previous-6day_outages-by-resource-type.csv",
    )
    export_resource_type_series(
        data,
        out_dir,
        "current",
        "generation-outages_current_outages-by-resource-type.csv",
    )


def main() -> None:
    out_dir = ensure_output_dir()
    data = fetch_generation_outages()

    print("\nClaves principales:")
    for key, value in data.items():
        print(f"- {key}: {type(value).__name__}")

    export_previous_series(data, out_dir)
    export_by_type_series(data, out_dir)


if __name__ == "__main__":
    main()
