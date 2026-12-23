from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pandas as pd

from f1_pipeline.dashboard.replay_service import replay_bundle
from f1_pipeline.dashboard.read_models import DashboardDataError, load_forecast
from f1_pipeline.dashboard.web_data import SCHEMA_VERSION, records, session_table
from f1_pipeline.replay.circle_of_doom import infer_race_window, parse_openf1_datetimes

SAMPLE_SECONDS = 2
OBSERVATION_STALENESS = pd.Timedelta(seconds=12)


def align(grid: pd.DataFrame, source: pd.DataFrame, time: str, fields: list[str], **kwargs) -> pd.DataFrame:
    if source.empty:
        return grid.assign(**dict.fromkeys(fields))
    values = source.assign(observed_at=parse_openf1_datetimes(source[time]))
    values = values.dropna(subset=["observed_at", "driver_number"])
    values["driver_number"] = values["driver_number"].astype(int)
    return pd.merge_asof(
        grid, values[["observed_at", "driver_number", *fields]].sort_values("observed_at"),
        left_on="time", right_on="observed_at", by="driver_number",
        direction="backward", **kwargs,
    ).drop(columns="observed_at")


def visible_events(facts: pd.DataFrame, end: pd.Timestamp) -> pd.DataFrame:
    if not {"available_at", "event_time"}.issubset(facts.columns):
        return facts.iloc[:0]
    event = pd.to_datetime(facts["event_time"], utc=True, errors="coerce")
    available = pd.to_datetime(facts["available_at"], utc=True, errors="coerce")
    release = event.where(event.ge(available), available).where(event.notna() & available.notna())
    return facts.assign(release=release).loc[release.le(end)].sort_values("release")


def replay_payload(
    key: int, *, manifest_dir: Path | None = None, decision_time: pd.Timestamp | None = None,
    include_forecast: bool = True,
    require_positions: bool = True,
) -> dict[str, Any]:
    bundle = replay_bundle(key, manifest_dir=manifest_dir, require_positions=require_positions)
    data = bundle.frames
    start, finish = infer_race_window(data["laps"], data["race_control"])
    end = finish if decision_time is None else min(finish, decision_time)
    if end < start:
        raise ValueError("Decision time is before session start.")
    times = pd.date_range(start, end, freq=pd.Timedelta(seconds=SAMPLE_SECONDS))
    if times[-1] < end:
        times = times.append(pd.DatetimeIndex([end]))
    roster = data["drivers"].dropna(subset=["driver_number"]).drop_duplicates("driver_number")
    numbers = sorted(roster["driver_number"].astype(int))
    if not numbers:
        raise ValueError("No recorded drivers are available for this session.")
    grid = pd.MultiIndex.from_product([times, numbers], names=["time", "driver_number"]).to_frame(index=False)
    grid = align(grid, data["location"], "date", ["x", "y"], tolerance=OBSERVATION_STALENESS)
    grid = align(grid, data["position"], "date", ["position"])
    grid = align(grid, data["laps"], "date_start", ["lap_number"])
    grid = align(grid, data["intervals"], "date", ["gap_to_leader"], tolerance=OBSERVATION_STALENESS)
    frame_columns = ("driver_number", "x", "y", "position", "lap_number", "gap_to_leader")
    values = json.loads(grid.reindex(columns=frame_columns).to_json(orient="values"))
    frames = [
        {"time": time.isoformat(), "cars": values[index:index + len(numbers)]}
        for index, time in zip(range(0, len(values), len(numbers)), times)
    ]
    events = {}
    for endpoint, fields in (
        ("race_control", ("message", "flag")),
        ("weather", ("air_temperature", "track_temperature", "rainfall")),
        ("pit", ("driver_number", "lap_number", "stop_duration_seconds")),
        ("stints", ("driver_number", "lap_start", "compound")),
    ):
        facts = visible_events(session_table(key, endpoint, manifest_dir), end)
        events[endpoint] = records(facts, ("release", "event_time", *fields))
    try:
        forecast = load_forecast(key, manifest_dir=manifest_dir) if include_forecast else pd.DataFrame()
    except DashboardDataError:
        forecast = pd.DataFrame()
    if {"valid_time", "available_at"}.issubset(forecast.columns):
        available = pd.to_datetime(forecast["available_at"], utc=True, errors="coerce")
        forecast = forecast.assign(release=available).loc[available.le(end)].sort_values("release")
    else:
        forecast = forecast.iloc[:0]
    events["forecast"] = records(forecast, ("release", "valid_time", "temperature_2m", "precipitation"))
    return {
        "version": SCHEMA_VERSION, "session": key, "status": bundle.status,
        "start": start.isoformat(), "end": end.isoformat(), "frames": frames, "events": events,
        "drivers": records(roster, ("driver_number", "name_acronym", "full_name", "team_colour")),
    }
