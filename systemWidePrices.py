import json
from datetime import datetime
from pathlib import Path

import pandas as pd
import requests


URL = "https://www.ercot.com/api/1/services/read/dashboards/system-wide-prices.json"
HEADERS = {
    "User-Agent": "mi-pipeline/1.0",
}

HUB_AVG_KEY = "hbHubAvg"
HUB_AVG_LABEL = "Hub Avg."

# La lista compartida contiene 14 elementos, incluyendo Hub Bus Avg.
PRICE_SERIES = [
    ("hbBusAvg", "Hub Bus Avg.", "hub-bus-avg"),
    ("hbHouston", "Hub Houston", "hub-houston"),
    ("hbNorth", "Hub North", "hub-north"),
    ("hbPan", "Hub Pan", "hub-pan"),
    ("hbSouth", "Hub South", "hub-south"),
    ("hbWest", "Hub West", "hub-west"),
    ("lzAen", "LZ AEN", "lz-aen"),
    ("lzCps", "LZ CPS", "lz-cps"),
    ("lzHouston", "LZ Houston", "lz-houston"),
    ("lzLcra", "LZ LCRA", "lz-lcra"),
    ("lzNorth", "LZ North", "lz-north"),
    ("lzRaybn", "LZ Rayburn", "lz-rayburn"),
    ("lzSouth", "LZ South", "lz-south"),
    ("lzWest", "LZ West", "lz-west"),
]


def ensure_output_dir() -> Path:
    today_folder = datetime.now().strftime("%Y%m%d")
    out_dir = Path("output") / today_folder
    out_dir.mkdir(parents=True, exist_ok=True)
    return out_dir


def fetch_system_wide_prices() -> dict:
    response = requests.get(URL, headers=HEADERS, timeout=30)
    response.raise_for_status()
    return response.json()


def save_raw_json(data: dict, out_dir: Path) -> None:
    raw_path = out_dir / "system-wide-prices.json"
    with open(raw_path, "w", encoding="utf-8") as file:
        json.dump(data, file, indent=2)
    print(f"JSON guardado en {raw_path}")


def build_output_frame(data: dict, selected_key: str) -> pd.DataFrame:
    dam_rows = data.get("damSppData", [])
    rt_rows = data.get("rtSppData", [])

    dam_frame = pd.DataFrame(dam_rows)
    rt_frame = pd.DataFrame(rt_rows)

    output_columns = [
        "DateTime",
        f"Day-Ahead {HUB_AVG_LABEL}",
        "Day-Ahead",
        f"Real-Time {HUB_AVG_LABEL}",
        "Real-Time",
    ]

    if dam_frame.empty:
        dam_frame = pd.DataFrame(columns=["DateTime", f"Day-Ahead {HUB_AVG_LABEL}", "Day-Ahead"])
    else:
        dam_frame["DateTime"] = pd.to_datetime(dam_frame["timestamp"], errors="coerce") + pd.Timedelta(
            minutes=15
        )
        dam_frame[f"Day-Ahead {HUB_AVG_LABEL}"] = pd.to_numeric(
            dam_frame[HUB_AVG_KEY], errors="coerce"
        )
        dam_frame["Day-Ahead"] = pd.to_numeric(dam_frame[selected_key], errors="coerce")
        dam_frame = dam_frame[["DateTime", f"Day-Ahead {HUB_AVG_LABEL}", "Day-Ahead"]]

    if rt_frame.empty:
        rt_frame = pd.DataFrame(columns=["DateTime", f"Real-Time {HUB_AVG_LABEL}", "Real-Time"])
    else:
        rt_frame["DateTime"] = pd.to_datetime(rt_frame["timestamp"], errors="coerce")
        rt_frame[f"Real-Time {HUB_AVG_LABEL}"] = pd.to_numeric(
            rt_frame[HUB_AVG_KEY], errors="coerce"
        )
        rt_frame["Real-Time"] = pd.to_numeric(rt_frame[selected_key], errors="coerce")
        rt_frame = rt_frame[["DateTime", f"Real-Time {HUB_AVG_LABEL}", "Real-Time"]]

    combined = pd.merge(rt_frame, dam_frame, on="DateTime", how="outer")
    combined = combined[output_columns]
    combined = combined.sort_values(by="DateTime", na_position="last")
    combined["DateTime"] = combined["DateTime"].dt.strftime("%Y-%m-%d %H:%M:%S")

    return combined


def export_price_series(data: dict, out_dir: Path) -> None:
    if not data.get("rtSppData") and not data.get("damSppData"):
        print("No se encontro informacion en rtSppData ni damSppData.")
        return

    for selected_key, selected_label, file_slug in PRICE_SERIES:
        output_path = out_dir / f"system-wide-prices_{file_slug}.csv"
        df = build_output_frame(data, selected_key)
        df.to_csv(output_path, index=False)
        print(f"CSV exportado: {output_path}")


def main() -> None:
    out_dir = ensure_output_dir()
    data = fetch_system_wide_prices()

    print("\nClaves principales:")
    for key, value in data.items():
        print(f"- {key}: {type(value).__name__}")

    save_raw_json(data, out_dir)
    export_price_series(data, out_dir)


if __name__ == "__main__":
    main()
