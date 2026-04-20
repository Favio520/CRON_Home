from __future__ import annotations

import argparse
import csv
import re
import zipfile
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Iterable

import openpyxl
import pandas as pd


DATA_PREPARATION_DIR = Path("Data_Preparation")
BASE_DIR = DATA_PREPARATION_DIR / "V1V2Creation"
OUTPUT_DIR = DATA_PREPARATION_DIR
AUXILIARY_OUTPUT_DIR_NAME = "Auxiliary_files"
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


@dataclass(frozen=True)
class V1BuildConfig:
    region_name: str
    location_name: str
    output_area_token: str
    weather_file_aliases: tuple[str, ...]
    outage_value_column: str
    wind_value_column: str
    solar_value_column: str
    demand_value_column: str

    @property
    def outage_header(self) -> str:
        return f"Outage_{self.region_name}"

    @property
    def wind_header(self) -> str:
        return f"WindPower_{self.region_name}"

    @property
    def solar_header(self) -> str:
        return f"Solar_{self.region_name}"

    @property
    def demand_header(self) -> str:
        return f"Demand_{self.region_name}"

    @property
    def temp_header(self) -> str:
        return f"Temp_{self.region_name}"


WEST_SNYDER_CONFIG = V1BuildConfig(
    region_name="West",
    location_name="Snyder",
    output_area_token="west_tx",
    weather_file_aliases=WEATHER_FILE_ALIASES,
    outage_value_column="TotalResourceMWZoneWest",
    wind_value_column="STWPF_LZ_WEST",
    solar_value_column="STPPF_CenterWest",
    demand_value_column="West",
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build the WEST/Snyder V1 input CSV.")
    parser.add_argument(
        "--input-dir",
        type=Path,
        default=None,
        help=(
            "Folder that contains the V1 inputs. If omitted, yesterday's "
            "Data_Preparation/YYYYMMDD folder is used."
        ),
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=None,
        help=(
            "Folder where the generated CSV will be written. If omitted, "
            "Auxiliary_files inside the input folder is used."
        ),
    )
    parser.add_argument(
        "--target-date",
        type=str,
        default=None,
        help="D+1 date in YYYY-MM-DD format. If omitted, it is inferred from the current-day CSV.",
    )
    return parser.parse_args()


def default_yesterday_folder(reference_date: date | None = None) -> Path:
    reference = reference_date or date.today()
    return DATA_PREPARATION_DIR / (reference - timedelta(days=1)).strftime("%Y%m%d")


def resolve_run_input_dir(input_dir: Path | None) -> Path:
    return input_dir if input_dir is not None else default_yesterday_folder()


def resolve_run_output_dir(output_dir: Path | None, input_dir: Path) -> Path:
    return output_dir if output_dir is not None else input_dir / AUXILIARY_OUTPUT_DIR_NAME


def infer_date_from_folder_name(folder: Path) -> date | None:
    if not re.fullmatch(r"20\d{6}", folder.name):
        return None
    return datetime.strptime(folder.name, "%Y%m%d").date()


def find_input_file(input_dir: Path, candidate_names: Iterable[str]) -> Path | None:
    for candidate_name in candidate_names:
        candidate_path = input_dir / candidate_name
        if candidate_path.is_file():
            return candidate_path

    for candidate_name in candidate_names:
        matches = sorted(path for path in input_dir.rglob(candidate_name) if path.is_file())
        if matches:
            return matches[0]

    return None


def resolve_input_file(input_dir: Path, candidate_names: Iterable[str]) -> Path:
    found = find_input_file(input_dir, candidate_names)
    if found is not None:
        return found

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

    if zip_path.suffix.lower() != ".zip":
        return None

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


def select_first_target_source_from_folder(
    folder: Path,
    target_date: date,
    patterns: Iterable[str],
) -> Path:
    candidates: list[tuple[datetime, Path]] = []
    for pattern in patterns:
        for source_path in folder.rglob(pattern):
            if not source_path.is_file():
                continue

            report_timestamp = infer_zip_report_timestamp(source_path)
            if report_timestamp is None:
                report_timestamp = report_timestamp_from_name(source_path.name)
            if report_timestamp is None or report_timestamp.date() != target_date:
                continue
            candidates.append((report_timestamp, source_path))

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
        return select_first_target_source_from_folder(
            legacy_folder,
            target_date,
            fallback_patterns,
        )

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


def build_current_day_residuals(csv_path: Path) -> list[object]:
    data = pd.read_csv(csv_path)
    data["Residual"] = (
        pd.to_numeric(data["Available Capacity"], errors="coerce")
        - pd.to_numeric(data["Demand"], errors="coerce")
    )
    values = data["Residual"].reset_index(drop=True)
    if len(values) < 24 * 12:
        raise ValueError("Current-day residual source does not contain 24 hourly buckets.")

    residuals: list[object] = []
    for bucket in range(24):
        start = bucket * 12
        chunk = values.iloc[start : start + 12].dropna()
        residuals.append("" if chunk.empty else round_half_up(chunk.mean(), 1))
    return residuals


def build_six_day_residuals(csv_path: Path, hours: int = 24) -> list[object]:
    data = pd.read_csv(csv_path)
    data["Residual"] = (
        pd.to_numeric(data["Available Seasonal Capacity"], errors="coerce")
        - pd.to_numeric(data["Demand Forecast"], errors="coerce")
    )
    values = data["Residual"].reset_index(drop=True)
    if len(values) < hours:
        raise ValueError(f"6-day residual source does not contain {hours} values.")
    return [
        "" if pd.isna(value) else round_half_up(value, 1)
        for value in values.iloc[:hours].tolist()
    ]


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


def blank_series(row_count: int) -> list[str]:
    return [""] * row_count


def fit_series_length(values: Iterable[object], row_count: int) -> list[object]:
    fitted = list(values)
    if len(fitted) < row_count:
        fitted.extend(blank_series(row_count - len(fitted)))
    return fitted[:row_count]


def build_series_or_blank(
    label: str,
    row_count: int,
    warnings: list[str],
    builder,
) -> list[object]:
    try:
        return fit_series_length(builder(), row_count)
    except Exception as exc:
        warnings.append(f"{label}: {exc}")
        return blank_series(row_count)


def missing_value(value: object) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        return value.strip() == ""
    try:
        return bool(pd.isna(value))
    except (TypeError, ValueError):
        return False


def format_decimal_series(values: Iterable[object]) -> list[str]:
    formatted: list[str] = []
    for value in values:
        if missing_value(value):
            formatted.append("")
            continue
        try:
            formatted.append(f"{round_half_up(float(value), 1):.1f}")
        except (TypeError, ValueError):
            formatted.append("")
    return formatted


def format_integer_series(values: Iterable[object]) -> list[str]:
    formatted: list[str] = []
    for value in values:
        if missing_value(value):
            formatted.append("")
            continue
        try:
            formatted.append(str(int(round(float(value)))))
        except (TypeError, ValueError):
            formatted.append("")
    return formatted


def write_output_csv(output_path: Path, columns: dict[str, list[object]]) -> None:
    decimal_prefixes = ("Outage_", "WindPower_", "Solar_", "Demand_")

    ordered_headers = list(columns.keys())
    row_count = len(columns["Time"])

    formatted_columns: dict[str, list[str]] = {}
    for header, values in columns.items():
        values = fit_series_length(values, row_count)
        if header == "Residual" or header.startswith(decimal_prefixes):
            formatted_columns[header] = format_decimal_series(values)
        else:
            formatted_columns[header] = format_integer_series(values)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(ordered_headers)
        for row_index in range(row_count):
            writer.writerow([formatted_columns[header][row_index] for header in ordered_headers])


def build_v1(config: V1BuildConfig) -> Path:
    args = parse_args()
    input_dir = resolve_run_input_dir(args.input_dir)
    output_dir = resolve_run_output_dir(args.output_dir, input_dir)
    warnings: list[str] = []

    if not input_dir.is_dir():
        raise FileNotFoundError(f"Input folder not found: {input_dir}")

    folder_date = infer_date_from_folder_name(input_dir)
    target_date = (
        datetime.strptime(args.target_date, "%Y-%m-%d").date()
        if args.target_date
        else None
    )
    if target_date is None:
        try:
            target_date = infer_target_date(input_dir)
        except Exception as exc:
            if folder_date is None:
                raise
            target_date = folder_date + timedelta(days=1)
            warnings.append(
                "Target date could not be inferred from the current-day file; "
                f"using {target_date.isoformat()} from the input folder date. Details: {exc}"
            )
    report_date = folder_date or target_date

    row_count = 48
    current_day_path = find_input_file(input_dir, CURRENT_DAY_FILE_ALIASES)
    six_day_path = find_input_file(input_dir, SIX_DAY_FILE_ALIASES)
    weather_path = find_input_file(input_dir, config.weather_file_aliases)

    if current_day_path is None:
        warnings.append("Residual current-day source was not found.")
        residuals = blank_series(24)
    else:
        residuals = build_series_or_blank(
            "Residual current-day",
            24,
            warnings,
            lambda: build_current_day_residuals(current_day_path),
        )

    if six_day_path is None:
        warnings.append("Residual six-day source was not found.")
        residuals.extend(blank_series(24))
    else:
        residuals.extend(
            build_series_or_blank(
                "Residual six-day",
                24,
                warnings,
                lambda: build_six_day_residuals(six_day_path),
            )
        )

    def optional_source(label: str, folder_name: str, patterns: Iterable[str]) -> Path | None:
        try:
            return select_first_target_source(input_dir, folder_name, report_date, patterns)
        except Exception as exc:
            warnings.append(f"{label} source: {exc}")
            return None

    outage_source = optional_source(config.outage_header, OUTAGE_DIR, OUTAGE_PATTERNS)
    wind_source = optional_source(config.wind_header, WIND_DIR, WIND_PATTERNS)
    solar_source = optional_source(config.solar_header, SOLAR_DIR, SOLAR_PATTERNS)
    demand_source = optional_source(config.demand_header, DEMAND_DIR, DEMAND_PATTERNS)

    outage = (
        build_series_or_blank(
            config.outage_header,
            row_count,
            warnings,
            lambda: extract_two_day_series(
                read_source_dataframe(outage_source),
                date_column="Date",
                hour_column="HourEnding",
                value_column=config.outage_value_column,
                target_date=target_date,
            ),
        )
        if outage_source is not None
        else blank_series(row_count)
    )
    wind = (
        build_series_or_blank(
            config.wind_header,
            row_count,
            warnings,
            lambda: extract_two_day_series(
                read_source_dataframe(wind_source),
                date_column="DELIVERY_DATE",
                hour_column="HOUR_ENDING",
                value_column=config.wind_value_column,
                target_date=target_date,
            ),
        )
        if wind_source is not None
        else blank_series(row_count)
    )
    solar = (
        build_series_or_blank(
            config.solar_header,
            row_count,
            warnings,
            lambda: extract_two_day_series(
                read_source_dataframe(solar_source),
                date_column="DELIVERY_DATE",
                hour_column="HOUR_ENDING",
                value_column=config.solar_value_column,
                target_date=target_date,
            ),
        )
        if solar_source is not None
        else blank_series(row_count)
    )
    demand = (
        build_series_or_blank(
            config.demand_header,
            row_count,
            warnings,
            lambda: extract_two_day_series(
                read_source_dataframe(demand_source),
                date_column="DeliveryDate",
                hour_column="HourEnding",
                value_column=config.demand_value_column,
                target_date=target_date,
            ),
        )
        if demand_source is not None
        else blank_series(row_count)
    )

    if weather_path is None:
        warnings.append("Weather source was not found.")
        weather = {}
    else:
        try:
            weather = build_weather_lookup(weather_path, target_date)
        except Exception as exc:
            warnings.append(f"Weather source: {exc}")
            weather = {}
    calendar_columns = build_calendar_columns(target_date)

    columns = {
        "Time": list(range(1, row_count + 1)),
        "Residual": residuals,
        config.outage_header: outage,
        config.wind_header: wind,
        config.solar_header: solar,
        config.demand_header: demand,
        config.temp_header: fit_series_length(weather.get("Temp_West", []), row_count),
        "Surface_Wind": fit_series_length(weather.get("Surface_Wind", []), row_count),
        "Cloud_Cover": fit_series_length(weather.get("Cloud_Cover", []), row_count),
        "RH": fit_series_length(weather.get("RH", []), row_count),
        "Weekday": calendar_columns["Weekday"],
        "Holiday": calendar_columns["Holiday"],
        "Month": calendar_columns["Month"],
    }

    output_path = output_dir / (
        f"Input_{target_date.strftime('%Y%m%d')}_{config.output_area_token}_v1.csv"
    )
    write_output_csv(output_path, columns)

    print(f"Created {output_path}")
    print(f"Region:        {config.region_name} ({config.location_name})")
    print(f"Input folder:  {input_dir}")
    print(f"Report date:   {report_date.isoformat()}")
    print(f"Target date:   {target_date.isoformat()}")
    print(f"Outage source: {outage_source.name if outage_source else '(missing)'}")
    print(f"Wind source:   {wind_source.name if wind_source else '(missing)'}")
    print(f"Solar source:  {solar_source.name if solar_source else '(missing)'}")
    print(f"Demand source: {demand_source.name if demand_source else '(missing)'}")
    if warnings:
        print("Warnings:")
        for warning in warnings:
            print(f"- {warning}")
    return output_path


def main() -> None:
    build_v1(WEST_SNYDER_CONFIG)


if __name__ == "__main__":
    main()
