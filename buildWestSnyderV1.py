from __future__ import annotations

import argparse
import csv
import re
import zipfile
from decimal import Decimal, ROUND_HALF_UP
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Iterable

import openpyxl
import pandas as pd


BASE_DIR = Path("data/V1V2Creation")
OUTPUT_DIR = Path("dataCompare")
WEATHER_FILE = "forecast_Snyder_.xlsx"
CURRENT_DAY_FILE = "supply-and-demand_pre_current-day.csv"
SIX_DAY_FILE = "supply-and-demand_pre_6day-forcast.csv"
CURRENT_DAY_FILE_ALIASES = (CURRENT_DAY_FILE, "supply-and-demand-current.csv")
SIX_DAY_FILE_ALIASES = (SIX_DAY_FILE, "supply-and-demand-six-day_forecast.csv")
WEATHER_FILE_ALIASES = (
    WEATHER_FILE,
    "TEMP-RH_Forcast_Snyder.xlsx",
    "nws_snyder_7day_hourly_compare.csv",
)

OUTAGE_DIR = "NP3-233-CD, Hourly Resource Outage Capacity"
WIND_DIR = "NP4-732-CD - Wind Power Production - Hourly Averaged Actual and Forecasted Values"
SOLAR_DIR = (
    "NP4-745-CD - Solar Power Production - Hourly Averaged Actual and Forecasted Values "
    "by Geographical Region"
)
DEMAND_DIR = "NP3-560-CD, Seven-Day Load Forecast by Forecast Zone"
OUTAGE_PATTERNS = ("*HRLYRESOUTCAPNP3233*.zip", "*HRLYRESOUTCAPNP3233*.csv")
WIND_PATTERNS = ("*WPPHRLYAVGACTNP4732*.zip", "*WPPHRLYAVGACTNP4732*.csv")
SOLAR_PATTERNS = ("*PVGRHRLYAVGACTGEONP4745*.zip", "*PVGRHRLYAVGACTGEONP4745*.csv")
DEMAND_PATTERNS = ("*LFCCONGESTNP3560*.zip", "*LFCCONGESTNP3560*.csv")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build the WEST/Snyder V1 input CSV.")
    parser.add_argument(
        "--input-dir",
        type=Path,
        default=BASE_DIR,
        help="Folder that contains the V1/V2 sample inputs.",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=OUTPUT_DIR,
        help="Folder where the generated CSV will be written.",
    )
    parser.add_argument(
        "--target-date",
        type=str,
        default=None,
        help="D+1 date in YYYY-MM-DD format. If omitted, it is inferred from the current-day CSV.",
    )
    return parser.parse_args()


def resolve_input_file(input_dir: Path, candidate_names: Iterable[str]) -> Path:
    for candidate_name in candidate_names:
        candidate_path = input_dir / candidate_name
        if candidate_path.is_file():
            return candidate_path

    available_names = ", ".join(candidate_names)
    raise FileNotFoundError(f"None of these files were found in {input_dir}: {available_names}")


def infer_target_date(input_dir: Path) -> date:
    current_day_path = resolve_input_file(input_dir, CURRENT_DAY_FILE_ALIASES)
    current_day = pd.read_csv(current_day_path, parse_dates=["DateTime"])
    return current_day["DateTime"].min().date()


def round_half_up(value: float, digits: int = 1) -> float:
    quantum = "1" if digits == 0 else f"0.{'0' * (digits - 1)}1"
    return float(Decimal(str(value)).quantize(Decimal(quantum), rounding=ROUND_HALF_UP))


def report_timestamp_from_name(name: str) -> datetime | None:
    match = re.search(r"(?P<date>20\d{6})\.(?P<time>\d{6})", name)
    if not match:
        return None
    return datetime.strptime(
        f"{match.group('date')}{match.group('time')}",
        "%Y%m%d%H%M%S",
    )


def infer_zip_report_timestamp(zip_path: Path) -> datetime | None:
    from_zip_name = report_timestamp_from_name(zip_path.name)
    if from_zip_name is not None:
        return from_zip_name

    with zipfile.ZipFile(zip_path) as archive:
        for member in archive.namelist():
            from_member_name = report_timestamp_from_name(Path(member).name)
            if from_member_name is not None:
                return from_member_name
    return None


def select_first_target_zip(folder: Path, target_date: date) -> Path:
    candidates: list[tuple[datetime, Path]] = []
    for zip_path in folder.glob("*.zip"):
        report_timestamp = infer_zip_report_timestamp(zip_path)
        if report_timestamp is None:
            continue
        if report_timestamp.date() == target_date:
            candidates.append((report_timestamp, zip_path))

    if not candidates:
        raise FileNotFoundError(f"No report found for {target_date.isoformat()} in {folder}")

    candidates.sort(key=lambda item: item[0])
    return candidates[0][1]


def select_first_target_source(
    input_dir: Path,
    legacy_folder_name: str,
    target_date: date,
    fallback_patterns: Iterable[str],
) -> Path:
    legacy_folder = input_dir / legacy_folder_name
    if legacy_folder.is_dir():
        return select_first_target_zip(legacy_folder, target_date)

    candidates: list[tuple[datetime, Path]] = []
    for pattern in fallback_patterns:
        for source_path in input_dir.rglob(pattern):
            if not source_path.is_file():
                continue

            report_timestamp = infer_zip_report_timestamp(source_path)
            if report_timestamp is None:
                report_timestamp = report_timestamp_from_name(source_path.name)
            if report_timestamp is None or report_timestamp.date() != target_date:
                continue
            candidates.append((report_timestamp, source_path))

    if not candidates:
        raise FileNotFoundError(
            f"No report found for {target_date.isoformat()} in {input_dir} "
            f"matching {legacy_folder_name}"
        )

    candidates.sort(key=lambda item: item[0])
    return candidates[0][1]


def read_first_csv_from_zip(zip_path: Path) -> pd.DataFrame:
    with zipfile.ZipFile(zip_path) as archive:
        members = [member for member in archive.namelist() if member.lower().endswith(".csv")]
        if not members:
            raise FileNotFoundError(f"No CSV file found inside {zip_path}")
        with archive.open(members[0]) as handle:
            return pd.read_csv(handle, encoding="utf-8-sig")


def read_source_dataframe(source_path: Path) -> pd.DataFrame:
    if source_path.suffix.lower() == ".zip":
        return read_first_csv_from_zip(source_path)
    return pd.read_csv(source_path, encoding="utf-8-sig")


def build_current_day_residuals(csv_path: Path) -> list[float]:
    data = pd.read_csv(csv_path)
    data["Residual"] = (
        pd.to_numeric(data["Available Capacity"], errors="coerce")
        - pd.to_numeric(data["Demand"], errors="coerce")
    )
    values = data["Residual"].dropna().reset_index(drop=True)
    if len(values) < 24 * 12:
        raise ValueError("Current-day residual source does not contain 24 hourly buckets.")

    residuals: list[float] = []
    for bucket in range(24):
        start = bucket * 12
        chunk = values.iloc[start : start + 12]
        residuals.append(round_half_up(chunk.mean(), 1))
    return residuals


def build_six_day_residuals(csv_path: Path, hours: int = 24) -> list[float]:
    data = pd.read_csv(csv_path)
    data["Residual"] = (
        pd.to_numeric(data["Available Seasonal Capacity"], errors="coerce")
        - pd.to_numeric(data["Demand Forecast"], errors="coerce")
    )
    values = data["Residual"].dropna().reset_index(drop=True)
    if len(values) < hours:
        raise ValueError(f"6-day residual source does not contain {hours} values.")
    return [round_half_up(value, 1) for value in values.iloc[:hours].tolist()]


def parse_source_date(value: object) -> date:
    return datetime.strptime(str(value).strip(), "%m/%d/%Y").date()


def parse_hour_ending(value: object) -> int:
    text = str(value).strip()
    if ":" in text:
        text = text.split(":", 1)[0]
    return int(text)


def normalize_day_hours(day_frame: pd.DataFrame, value_column: str) -> list[float]:
    grouped = (
        day_frame.groupby("_hour_ending", sort=True)[value_column]
        .mean()
        .to_dict()
    )

    normalized: dict[int, float] = {hour: float(value) for hour, value in grouped.items()}
    for hour in range(1, 25):
        if hour in normalized:
            continue

        previous_hours = [candidate for candidate in normalized if candidate < hour]
        next_hours = [candidate for candidate in normalized if candidate > hour]

        if previous_hours and next_hours:
            previous_value = normalized[max(previous_hours)]
            next_value = normalized[min(next_hours)]
            normalized[hour] = (previous_value + next_value) / 2
        elif previous_hours:
            normalized[hour] = normalized[max(previous_hours)]
        elif next_hours:
            normalized[hour] = normalized[min(next_hours)]
        else:
            raise ValueError(f"Could not normalize hourly values for {value_column}")

    return [round_half_up(normalized[hour], 1) for hour in range(1, 25)]


def extract_day_series(
    frame: pd.DataFrame,
    date_column: str,
    hour_column: str,
    value_column: str,
    target_date: date,
    day_count: int,
) -> list[float]:
    end_date = target_date + timedelta(days=day_count - 1)
    work = frame.copy()
    work["_delivery_date"] = work[date_column].map(parse_source_date)
    work["_hour_ending"] = work[hour_column].map(parse_hour_ending)
    work = work[
        work["_delivery_date"].between(target_date, end_date)
        & work["_hour_ending"].between(1, 24)
    ]
    work = work.sort_values(["_delivery_date", "_hour_ending"], kind="stable")
    work[value_column] = pd.to_numeric(work[value_column], errors="coerce")

    values: list[float] = []
    for offset in range(day_count):
        current_date = target_date + timedelta(days=offset)
        day_frame = work[work["_delivery_date"] == current_date]
        if day_frame.empty:
            raise ValueError(
                f"No rows found in {value_column} for {current_date.isoformat()}."
            )
        values.extend(normalize_day_hours(day_frame, value_column))

    expected_rows = day_count * 24
    if len(values) != expected_rows:
        raise ValueError(
            f"Expected {expected_rows} rows in {value_column}, found {len(values)} "
            f"for {target_date.isoformat()}."
        )
    return values


def extract_two_day_series(
    frame: pd.DataFrame,
    date_column: str,
    hour_column: str,
    value_column: str,
    target_date: date,
) -> list[float]:
    return extract_day_series(
        frame=frame,
        date_column=date_column,
        hour_column=hour_column,
        value_column=value_column,
        target_date=target_date,
        day_count=2,
    )


def find_weather_header_row(sheet: openpyxl.worksheet.worksheet.Worksheet) -> int:
    for row_index in range(1, sheet.max_row + 1):
        if sheet.cell(row_index, 1).value == "Time":
            return row_index
    raise ValueError(f"Could not find the weather table header in {sheet.title}")


def parse_inline_number(value: object) -> int:
    if value is None:
        raise ValueError("Missing numeric weather value.")
    if isinstance(value, (int, float)):
        return int(round(float(value)))

    match = re.search(r"-?\d+(?:\.\d+)?", str(value))
    if not match:
        raise ValueError(f"Could not parse a numeric value from {value!r}")
    return int(round(float(match.group(0))))


def parse_ratio_as_percent(value: object) -> int:
    if value is None:
        raise ValueError("Missing percentage weather value.")
    if isinstance(value, (int, float)):
        number = float(value)
        if number <= 1:
            number *= 100
        return int(round(number))
    return parse_inline_number(value)


def normalize_header_name(value: object) -> str:
    text = str(value or "").strip().lower()
    text = text.replace("Â", "").replace("°", "")
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


def resolve_frame_column(columns: Iterable[object], *candidate_names: str) -> str:
    normalized_columns = {
        normalize_header_name(column): str(column)
        for column in columns
    }
    for candidate_name in candidate_names:
        resolved = normalized_columns.get(normalize_header_name(candidate_name))
        if resolved is not None:
            return resolved

    raise ValueError(f"Could not find any of these columns: {', '.join(candidate_names)}")


def parse_weather_hour(value: object) -> int:
    if value is None:
        raise ValueError("Missing weather hour.")
    if hasattr(value, "hour"):
        return int(value.hour)
    match = re.search(r"(\d{1,2})", str(value))
    if not match:
        raise ValueError(f"Could not parse the weather hour from {value!r}")
    return int(match.group(1))


def normalize_weather_hour_map(hour_map: dict[int, float]) -> list[int]:
    normalized = {hour: float(value) for hour, value in hour_map.items()}
    for hour in range(24):
        if hour in normalized:
            continue

        previous_hours = [candidate for candidate in normalized if candidate < hour]
        next_hours = [candidate for candidate in normalized if candidate > hour]

        if previous_hours and next_hours:
            previous_value = normalized[max(previous_hours)]
            next_value = normalized[min(next_hours)]
            normalized[hour] = (previous_value + next_value) / 2
        elif previous_hours:
            normalized[hour] = normalized[max(previous_hours)]
        elif next_hours:
            normalized[hour] = normalized[min(next_hours)]
        else:
            raise ValueError("Could not normalize weather hours.")

    return [int(round(normalized[hour])) for hour in range(24)]


def extract_weather_series_from_flat_frame(
    frame: pd.DataFrame,
    timestamp_column: str,
    value_column: str,
    target_date: date,
    day_count: int,
    parser,
) -> list[int]:
    work = frame.copy()
    work["_timestamp"] = pd.to_datetime(work[timestamp_column], errors="coerce")
    work = work.dropna(subset=["_timestamp", value_column])
    work["_delivery_date"] = work["_timestamp"].dt.date
    work["_hour"] = work["_timestamp"].dt.hour
    work["_parsed_value"] = work[value_column].map(parser)

    wanted_dates = [target_date + timedelta(days=offset) for offset in range(day_count)]
    values: list[int] = []

    for wanted in wanted_dates:
        day_frame = work[work["_delivery_date"] == wanted]
        if day_frame.empty:
            raise ValueError(f"No weather rows found for {wanted.isoformat()} in {value_column}.")

        hour_map = (
            day_frame.groupby("_hour", sort=True)["_parsed_value"]
            .mean()
            .to_dict()
        )
        values.extend(normalize_weather_hour_map(hour_map))

    return values


def build_weather_lookup_from_flat_sheet(
    workbook_path: Path,
    target_date: date,
    day_count: int,
) -> dict[str, list[int]]:
    frame = pd.read_excel(workbook_path)
    timestamp_column = resolve_frame_column(frame.columns, "Hour (CST)")
    temp_column = resolve_frame_column(frame.columns, "Temperature (F)", "Temperature")
    wind_column = resolve_frame_column(frame.columns, "Surface Wind (mph)", "Surface Wind")
    cloud_column = resolve_frame_column(frame.columns, "Sky Cover (%)", "Sky Cover")
    humidity_column = resolve_frame_column(
        frame.columns,
        "Relative Humidity (%)",
        "Relative Humidity",
    )

    return {
        "Temp_West": extract_weather_series_from_flat_frame(
            frame,
            timestamp_column=timestamp_column,
            value_column=temp_column,
            target_date=target_date,
            day_count=day_count,
            parser=parse_inline_number,
        ),
        "Surface_Wind": extract_weather_series_from_flat_frame(
            frame,
            timestamp_column=timestamp_column,
            value_column=wind_column,
            target_date=target_date,
            day_count=day_count,
            parser=parse_inline_number,
        ),
        "Cloud_Cover": extract_weather_series_from_flat_frame(
            frame,
            timestamp_column=timestamp_column,
            value_column=cloud_column,
            target_date=target_date,
            day_count=day_count,
            parser=parse_ratio_as_percent,
        ),
        "RH": extract_weather_series_from_flat_frame(
            frame,
            timestamp_column=timestamp_column,
            value_column=humidity_column,
            target_date=target_date,
            day_count=day_count,
            parser=parse_ratio_as_percent,
        ),
    }


def build_weather_lookup_from_hourly_csv(
    csv_path: Path,
    target_date: date,
    day_count: int,
) -> dict[str, list[int]]:
    frame = pd.read_csv(csv_path)

    required_headers = ["Time", "Temp", "Wind", "Cloud Cover", "Humidity"]
    missing = [header for header in required_headers if header not in frame.columns]
    if missing:
        raise ValueError(f"Weather file {csv_path.name} is missing columns: {', '.join(missing)}")

    return {
        "Temp_West": extract_weather_series_from_flat_frame(
            frame,
            timestamp_column="Time",
            value_column="Temp",
            target_date=target_date,
            day_count=day_count,
            parser=parse_inline_number,
        ),
        "Surface_Wind": extract_weather_series_from_flat_frame(
            frame,
            timestamp_column="Time",
            value_column="Wind",
            target_date=target_date,
            day_count=day_count,
            parser=parse_inline_number,
        ),
        "Cloud_Cover": extract_weather_series_from_flat_frame(
            frame,
            timestamp_column="Time",
            value_column="Cloud Cover",
            target_date=target_date,
            day_count=day_count,
            parser=parse_ratio_as_percent,
        ),
        "RH": extract_weather_series_from_flat_frame(
            frame,
            timestamp_column="Time",
            value_column="Humidity",
            target_date=target_date,
            day_count=day_count,
            parser=parse_ratio_as_percent,
        ),
    }


def build_weather_lookup(
    workbook_path: Path,
    target_date: date,
    day_count: int = 2,
) -> dict[str, list[int]]:
    if workbook_path.suffix.lower() == ".csv":
        return build_weather_lookup_from_hourly_csv(workbook_path, target_date, day_count)

    workbook = openpyxl.load_workbook(workbook_path, data_only=True)
    if workbook.sheetnames:
        first_sheet = workbook[workbook.sheetnames[0]]
        first_header = first_sheet.cell(1, 1).value
        if first_header == "Hour (CST)":
            return build_weather_lookup_from_flat_sheet(workbook_path, target_date, day_count)

    wanted_dates = [target_date + timedelta(days=offset) for offset in range(day_count)]

    temperatures: list[int] = []
    winds: list[int] = []
    clouds: list[int] = []
    humidities: list[int] = []

    for wanted in wanted_dates:
        matched_sheet = None
        for sheet_name in workbook.sheetnames:
            sheet = workbook[sheet_name]
            title = str(sheet.cell(1, 1).value or "")
            if wanted.strftime("%m/%d") in title:
                matched_sheet = sheet
                break

        if matched_sheet is None:
            raise ValueError(f"Could not find a weather sheet for {wanted.isoformat()}")

        header_row = find_weather_header_row(matched_sheet)
        headers = [matched_sheet.cell(header_row, column).value for column in range(1, 12)]
        positions = {header: index + 1 for index, header in enumerate(headers)}

        required_headers = ["Temp.", "Cloud Cover", "Humidity", "Wind"]
        missing = [header for header in required_headers if header not in positions]
        if missing:
            raise ValueError(
                f"Sheet {matched_sheet.title} is missing weather columns: {', '.join(missing)}"
            )

        temp_map: dict[int, int] = {}
        wind_map: dict[int, int] = {}
        cloud_map: dict[int, int] = {}
        humidity_map: dict[int, int] = {}

        for row in range(header_row + 1, matched_sheet.max_row + 1):
            hour_value = matched_sheet.cell(row, positions["Time"]).value
            if hour_value is None:
                continue

            hour = parse_weather_hour(hour_value)
            temp_map[hour] = parse_inline_number(matched_sheet.cell(row, positions["Temp."]).value)
            wind_map[hour] = parse_inline_number(matched_sheet.cell(row, positions["Wind"]).value)
            cloud_map[hour] = parse_ratio_as_percent(
                matched_sheet.cell(row, positions["Cloud Cover"]).value
            )
            humidity_map[hour] = parse_ratio_as_percent(
                matched_sheet.cell(row, positions["Humidity"]).value
            )

        temperatures.extend(normalize_weather_hour_map(temp_map))
        winds.extend(normalize_weather_hour_map(wind_map))
        clouds.extend(normalize_weather_hour_map(cloud_map))
        humidities.extend(normalize_weather_hour_map(humidity_map))

    return {
        "Temp_West": temperatures,
        "Surface_Wind": winds,
        "Cloud_Cover": clouds,
        "RH": humidities,
    }


def us_federal_holidays(year: int) -> set[date]:
    def nth_weekday(month: int, weekday: int, occurrence: int) -> date:
        first = date(year, month, 1)
        offset = (weekday - first.weekday()) % 7
        return first + timedelta(days=offset + 7 * (occurrence - 1))

    def last_weekday(month: int, weekday: int) -> date:
        if month == 12:
            cursor = date(year + 1, 1, 1) - timedelta(days=1)
        else:
            cursor = date(year, month + 1, 1) - timedelta(days=1)
        while cursor.weekday() != weekday:
            cursor -= timedelta(days=1)
        return cursor

    def observed(day: date) -> date:
        if day.weekday() == 5:
            return day - timedelta(days=1)
        if day.weekday() == 6:
            return day + timedelta(days=1)
        return day

    holidays = {
        observed(date(year, 1, 1)),
        nth_weekday(1, 0, 3),
        nth_weekday(2, 0, 3),
        last_weekday(5, 0),
        observed(date(year, 6, 19)),
        observed(date(year, 7, 4)),
        nth_weekday(9, 0, 1),
        nth_weekday(10, 0, 2),
        observed(date(year, 11, 11)),
        nth_weekday(11, 3, 4),
        observed(date(year, 12, 25)),
    }
    return holidays


def build_calendar_columns(target_date: date, day_count: int = 2) -> dict[str, list[int]]:
    days = [target_date + timedelta(days=offset) for offset in range(day_count)]
    holidays_by_year = {day.year: us_federal_holidays(day.year) for day in set(days)}

    weekday_values: list[int] = []
    holiday_values: list[int] = []
    month_values: list[int] = []

    for day_value in days:
        weekday_number = day_value.weekday() + 1
        holiday_number = 2 if day_value in holidays_by_year[day_value.year] else 1
        weekday_values.extend([weekday_number] * 24)
        holiday_values.extend([holiday_number] * 24)
        month_values.extend([day_value.month] * 24)

    return {
        "Weekday": weekday_values,
        "Holiday": holiday_values,
        "Month": month_values,
    }


def format_decimal_series(values: Iterable[float]) -> list[str]:
    return [f"{round_half_up(float(value), 1):.1f}" for value in values]


def format_integer_series(values: Iterable[int]) -> list[str]:
    return [str(int(value)) for value in values]


def write_output_csv(output_path: Path, columns: dict[str, list[object]]) -> None:
    decimal_columns = {
        "Residual",
        "Outage_West",
        "WindPower_West",
        "Solar_West",
        "Demand_West",
    }

    ordered_headers = list(columns.keys())
    row_count = len(columns["Time"])

    formatted_columns: dict[str, list[str]] = {}
    for header, values in columns.items():
        if header in decimal_columns:
            formatted_columns[header] = format_decimal_series(values)
        else:
            formatted_columns[header] = format_integer_series(values)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(ordered_headers)
        for row_index in range(row_count):
            writer.writerow([formatted_columns[header][row_index] for header in ordered_headers])


def main() -> None:
    args = parse_args()
    input_dir = args.input_dir
    output_dir = args.output_dir
    target_date = (
        datetime.strptime(args.target_date, "%Y-%m-%d").date()
        if args.target_date
        else infer_target_date(input_dir)
    )

    current_day_path = resolve_input_file(input_dir, CURRENT_DAY_FILE_ALIASES)
    six_day_path = resolve_input_file(input_dir, SIX_DAY_FILE_ALIASES)
    weather_path = resolve_input_file(input_dir, WEATHER_FILE_ALIASES)

    residuals = build_current_day_residuals(current_day_path)
    residuals.extend(build_six_day_residuals(six_day_path))

    outage_zip = select_first_target_source(input_dir, OUTAGE_DIR, target_date, OUTAGE_PATTERNS)
    wind_zip = select_first_target_source(input_dir, WIND_DIR, target_date, WIND_PATTERNS)
    solar_zip = select_first_target_source(input_dir, SOLAR_DIR, target_date, SOLAR_PATTERNS)
    demand_zip = select_first_target_source(input_dir, DEMAND_DIR, target_date, DEMAND_PATTERNS)

    outage = extract_two_day_series(
        read_source_dataframe(outage_zip),
        date_column="Date",
        hour_column="HourEnding",
        value_column="TotalResourceMWZoneWest",
        target_date=target_date,
    )
    wind = extract_two_day_series(
        read_source_dataframe(wind_zip),
        date_column="DELIVERY_DATE",
        hour_column="HOUR_ENDING",
        value_column="STWPF_LZ_WEST",
        target_date=target_date,
    )
    solar = extract_two_day_series(
        read_source_dataframe(solar_zip),
        date_column="DELIVERY_DATE",
        hour_column="HOUR_ENDING",
        value_column="STPPF_CenterWest",
        target_date=target_date,
    )
    demand = extract_two_day_series(
        read_source_dataframe(demand_zip),
        date_column="DeliveryDate",
        hour_column="HourEnding",
        value_column="West",
        target_date=target_date,
    )

    weather = build_weather_lookup(weather_path, target_date)
    calendar_columns = build_calendar_columns(target_date)

    columns = {
        "Time": list(range(1, 49)),
        "Residual": residuals,
        "Outage_West": outage,
        "WindPower_West": wind,
        "Solar_West": solar,
        "Demand_West": demand,
        "Temp_West": weather["Temp_West"],
        "Surface_Wind": weather["Surface_Wind"],
        "Cloud_Cover": weather["Cloud_Cover"],
        "RH": weather["RH"],
        "Weekday": calendar_columns["Weekday"],
        "Holiday": calendar_columns["Holiday"],
        "Month": calendar_columns["Month"],
    }

    output_path = output_dir / f"Input_{target_date.strftime('%Y%m%d')}_west_tx_v1.csv"
    write_output_csv(output_path, columns)

    print(f"Created {output_path}")
    print(f"Outage source: {outage_zip.name}")
    print(f"Wind source:   {wind_zip.name}")
    print(f"Solar source:  {solar_zip.name}")
    print(f"Demand source: {demand_zip.name}")


if __name__ == "__main__":
    main()
