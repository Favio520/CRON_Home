from __future__ import annotations

from datetime import datetime
from pathlib import Path

from buildWestSnyderV1 import (
    CURRENT_DAY_FILE,
    CURRENT_DAY_FILE_ALIASES,
    DEMAND_DIR,
    DEMAND_PATTERNS,
    OUTAGE_DIR,
    OUTPUT_DIR,
    OUTAGE_PATTERNS,
    SIX_DAY_FILE,
    SIX_DAY_FILE_ALIASES,
    SOLAR_DIR,
    SOLAR_PATTERNS,
    WEATHER_FILE,
    WEATHER_FILE_ALIASES,
    WIND_DIR,
    WIND_PATTERNS,
    build_calendar_columns,
    build_current_day_residuals,
    build_six_day_residuals,
    build_weather_lookup,
    extract_day_series,
    infer_target_date,
    parse_args,
    read_source_dataframe,
    resolve_input_file,
    select_first_target_source,
    write_output_csv,
)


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
    residuals.extend(build_six_day_residuals(six_day_path, hours=144))

    outage_zip = select_first_target_source(input_dir, OUTAGE_DIR, target_date, OUTAGE_PATTERNS)
    wind_zip = select_first_target_source(input_dir, WIND_DIR, target_date, WIND_PATTERNS)
    solar_zip = select_first_target_source(input_dir, SOLAR_DIR, target_date, SOLAR_PATTERNS)
    demand_zip = select_first_target_source(input_dir, DEMAND_DIR, target_date, DEMAND_PATTERNS)

    outage = extract_day_series(
        read_source_dataframe(outage_zip),
        date_column="Date",
        hour_column="HourEnding",
        value_column="TotalResourceMWZoneWest",
        target_date=target_date,
        day_count=7,
    )
    wind = extract_day_series(
        read_source_dataframe(wind_zip),
        date_column="DELIVERY_DATE",
        hour_column="HOUR_ENDING",
        value_column="STWPF_LZ_WEST",
        target_date=target_date,
        day_count=7,
    )
    solar = extract_day_series(
        read_source_dataframe(solar_zip),
        date_column="DELIVERY_DATE",
        hour_column="HOUR_ENDING",
        value_column="STPPF_CenterWest",
        target_date=target_date,
        day_count=7,
    )
    demand = extract_day_series(
        read_source_dataframe(demand_zip),
        date_column="DeliveryDate",
        hour_column="HourEnding",
        value_column="West",
        target_date=target_date,
        day_count=7,
    )

    weather = build_weather_lookup(weather_path, target_date, day_count=7)
    calendar_columns = build_calendar_columns(target_date, day_count=7)

    columns = {
        "Time": list(range(1, 169)),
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

    output_path = output_dir / f"Input_{target_date.strftime('%Y%m%d')}_west_tx_v2.csv"
    write_output_csv(output_path, columns)

    print(f"Created {output_path}")
    print(f"Outage source: {outage_zip.name}")
    print(f"Wind source:   {wind_zip.name}")
    print(f"Solar source:  {solar_zip.name}")
    print(f"Demand source: {demand_zip.name}")


if __name__ == "__main__":
    main()
