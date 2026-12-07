from __future__ import annotations

import math
from typing import Any

import pandas as pd


def _numeric(value: Any) -> float | None:
    number = pd.to_numeric(value, errors="coerce")
    return None if pd.isna(number) else float(number)


def _circular_mean_degrees(from_degrees: float, to_degrees: float, fraction: float) -> float:
    radians_from = math.radians(from_degrees)
    radians_to = math.radians(to_degrees)
    x = math.cos(radians_from) * (1 - fraction) + math.cos(radians_to) * fraction
    y = math.sin(radians_from) * (1 - fraction) + math.sin(radians_to) * fraction
    return (math.degrees(math.atan2(y, x)) + 360) % 360


def interpolate_forecast(forecast: pd.DataFrame, target: pd.Timestamp) -> dict[str, Any] | None:
    """Linearly interpolate the hourly Open-Meteo forecast at a target time.

    Open-Meteo only publishes hourly points; a target between two hours is
    blended from its two neighbours instead of snapping to the next full
    hour. Wind direction is a circular quantity, so it is blended over the
    shorter arc rather than interpolated as a plain number.
    """
    if forecast.empty:
        return None
    ordered = (
        forecast.assign(
            _valid_time=pd.to_datetime(forecast["valid_time"], utc=True, errors="coerce")
        )
        .dropna(subset=["_valid_time"])
        .sort_values("_valid_time")
    )
    before = ordered[ordered["_valid_time"].le(target)].tail(1)
    after = ordered[ordered["_valid_time"].gt(target)].head(1)
    if before.empty or after.empty:
        return None
    before_row, after_row = before.iloc[0], after.iloc[0]
    span = (after_row["_valid_time"] - before_row["_valid_time"]).total_seconds()
    fraction = (
        0.0
        if span <= 0
        else max(0.0, min(1.0, (target - before_row["_valid_time"]).total_seconds() / span))
    )

    def lerp(column: str) -> float | None:
        left = _numeric(before_row.get(column))
        right = _numeric(after_row.get(column))
        return None if left is None or right is None else left + (right - left) * fraction

    def rain_value(row: pd.Series) -> float | None:
        value = _numeric(row.get("rain"))
        return value if value is not None else _numeric(row.get("precipitation"))

    before_rain, after_rain = rain_value(before_row), rain_value(after_row)
    rain = (
        None
        if before_rain is None or after_rain is None
        else before_rain + (after_rain - before_rain) * fraction
    )
    before_direction = _numeric(before_row.get("wind_direction_10m"))
    after_direction = _numeric(after_row.get("wind_direction_10m"))
    wind_direction = (
        None
        if before_direction is None or after_direction is None
        else _circular_mean_degrees(before_direction, after_direction, fraction)
    )
    wind_speed_kmh = lerp("wind_speed_10m")
    return {
        "temperature": lerp("temperature_2m"),
        "rain": rain,
        "wind_speed_ms": None if wind_speed_kmh is None else wind_speed_kmh / 3.6,
        "wind_direction": wind_direction,
        "interpolated": 0.0001 < fraction < 0.9999,
    }
