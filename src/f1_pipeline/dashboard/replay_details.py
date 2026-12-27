from __future__ import annotations

import json
import math
from typing import Any

import pandas as pd

from f1_pipeline.temporal import TemporalCutError, cut_facts


def timestamp(value: Any) -> str | None:
    timestamp = pd.to_datetime(value, utc=True, errors="coerce")
    if not isinstance(timestamp, pd.Timestamp) or pd.isna(timestamp):
        return None
    return timestamp.isoformat()


def _number(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _text(value: Any) -> str:
    return "" if value is None or pd.isna(value) else str(value)


def cut(frame: pd.DataFrame, decision_time: pd.Timestamp) -> pd.DataFrame:
    if frame.empty:
        return frame
    try:
        return cut_facts(frame, decision_time=decision_time)
    except TemporalCutError:
        return frame.iloc[0:0]


def weather_records(frame: pd.DataFrame) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for record in frame.to_dict(orient="records"):
        event_time = timestamp(record.get("event_time"))
        if event_time is None:
            continue
        rows.append(
            {
                "event_time": event_time,
                "available_at": timestamp(record.get("available_at")) or event_time,
                "air_temperature": _number(record.get("air_temperature")),
                "track_temperature": _number(record.get("track_temperature")),
                "humidity": _number(record.get("humidity")),
                "pressure": _number(record.get("pressure")),
                "rainfall": _number(record.get("rainfall")),
                "wind_speed": _number(record.get("wind_speed")),
                "wind_direction": _number(record.get("wind_direction")),
            }
        )
    return rows


def forecast_records(
    frame: pd.DataFrame,
    decision_time: pd.Timestamp,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for record in frame.to_dict(orient="records"):
        available_at = pd.to_datetime(
            record.get("available_at"), utc=True, errors="coerce"
        )
        valid_time = timestamp(record.get("valid_time"))
        if (
            not isinstance(available_at, pd.Timestamp)
            or pd.isna(available_at)
            or available_at > decision_time
            or valid_time is None
        ):
            continue
        rows.append(
            {
                "snapshot_id": _text(record.get("snapshot_id")),
                "available_at": available_at.isoformat(),
                "run_initialized_at": timestamp(record.get("run_initialized_at")),
                "valid_time": valid_time,
                "temperature": _number(record.get("temperature_2m")),
                "precipitation": _number(record.get("precipitation")),
                "rain": _number(record.get("rain")),
                "wind_speed": _number(record.get("wind_speed_10m")),
                "wind_direction": _number(record.get("wind_direction_10m")),
            }
        )
    return rows


def replay_weather_forecasts(frame: pd.DataFrame, start: pd.Timestamp, cutoff: pd.Timestamp) -> tuple[list[dict], list[dict]]:
    if "availability_basis" not in frame:
        return [], []
    within_replay = frame.loc[frame["valid_time"].between(start.floor("h"), cutoff.ceil("h") + pd.Timedelta(hours=1))]
    basis = within_replay["availability_basis"]
    verified = within_replay.loc[basis.isin(("observed_capture", "provider_publication_timestamp"))]
    historical = within_replay.loc[basis.eq("conservative_documented_latency")]
    return forecast_records(verified, cutoff), forecast_records(historical, cutoff)


def race_control_records(frame: pd.DataFrame) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for record in frame.to_dict(orient="records"):
        event_time = timestamp(record.get("event_time"))
        if event_time is None:
            continue
        available_at = timestamp(record.get("available_at")) or event_time
        rows.append(
            {
                "event_time": event_time,
                "available_at_ms": pd.Timestamp(available_at).timestamp() * 1000,
                "lap_number": _number(record.get("lap_number")),
                "category": _text(record.get("category")),
                "flag": _text(record.get("flag")),
                "message": _text(record.get("message")),
            }
        )
    return rows


def pit_records(frame: pd.DataFrame) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for record in frame.to_dict(orient="records"):
        event_time = timestamp(record.get("event_time"))
        if event_time is None:
            continue
        pit_duration = _number(record.get("pit_duration_seconds"))
        lane_duration = _number(record.get("lane_duration_seconds"))
        interval_duration = lane_duration if lane_duration is not None else pit_duration
        entry_time = (
            (
                pd.Timestamp(event_time)
                - pd.to_timedelta(interval_duration, unit="s")
            ).isoformat()
            if interval_duration is not None and interval_duration >= 0
            else None
        )
        rows.append(
            {
                "event_time": event_time,
                "available_at": timestamp(record.get("available_at")) or event_time,
                "entry_time": entry_time,
                "exit_time": event_time,
                "driver_number": _number(record.get("driver_number")),
                "lap_number": _number(record.get("lap_number")),
                "pit_duration": pit_duration,
                "lane_duration": lane_duration,
                "stop_duration": _number(record.get("stop_duration_seconds")),
            }
        )
    return rows


def _json_list(value: Any) -> list[Any]:
    if not isinstance(value, str):
        return []
    try:
        result = json.loads(value)
    except json.JSONDecodeError:
        return []
    return result if isinstance(result, list) else []


def strategy_records(frame: pd.DataFrame) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for record in frame.to_dict(orient="records"):
        decision_time = timestamp(record.get("decision_time"))
        if decision_time is None:
            continue
        rows.append(
            {
                "calculation_id": _text(record.get("calculation_id")),
                "decision_time": decision_time,
                "status": _text(record.get("status")),
                "trigger_type": _text(record.get("trigger_type")),
                "lap": _number(record.get("lap_number")),
                "race_status": _text(record.get("race_status")),
                "current_compound": _text(record.get("current_compound")),
                "current_position": _number(record.get("current_position")),
                "action": _text(record.get("action")),
                "pit_lap": _number(record.get("recommended_pit_lap")),
                "laps_until_pit": _number(record.get("laps_until_pit")),
                "next_compound": _text(record.get("next_compound")),
                "exit_position": _number(record.get("expected_exit_position")),
                "finish_position": _number(record.get("expected_finish_position")),
                "remaining_seconds": _number(record.get("expected_remaining_seconds")),
                "ahead_driver": _number(record.get("ahead_driver")),
                "behind_driver": _number(record.get("behind_driver")),
                "gap_ahead": _number(record.get("gap_ahead_seconds")),
                "gap_behind": _number(record.get("gap_behind_seconds")),
                "traffic": _text(record.get("traffic_state")),
                "plan": _json_list(record.get("plan_json")),
                "reasons": _json_list(record.get("reasons_json")),
            }
        )
    return rows


def strategy_evaluations(frame: pd.DataFrame) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for record in frame.to_dict(orient="records"):
        revealed_at = timestamp(record.get("revealed_at"))
        if revealed_at is None:
            continue
        rows.append(
            {
                "revealed_at": revealed_at,
                "actual_pit_lap": _number(record.get("actual_pit_lap")),
                "actual_compound": _text(record.get("actual_compound")),
                "recommended_pit_lap": _number(record.get("recommended_pit_lap")),
                "recommended_compound": _text(record.get("recommended_compound")),
                "lap_error": _number(record.get("lap_error")),
                "within_one_lap": bool(record.get("within_one_lap")),
                "within_two_laps": bool(record.get("within_two_laps")),
                "compound_match": bool(record.get("compound_match")),
            }
        )
    return rows
