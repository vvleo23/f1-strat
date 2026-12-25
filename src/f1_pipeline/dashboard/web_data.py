from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pandas as pd

from f1_pipeline.analysis.championship_positions import (
    SCORING_SEASONS, position_ranges, remaining_points, scoring_calendar,
)
from f1_pipeline.analysis.teammate_comparison import session_conditions
from f1_pipeline.dashboard.read_models import (
    DashboardDataError, SeasonCatalog, available_seasons,
    load_latest_standings, load_scoring_standings, load_season_catalog, load_starting_grids,
    load_session_bundle, load_session_data_states, load_standings_history,
    load_weekend_weather_metadata, source_meeting_key, source_session_key,
)
from f1_pipeline.dashboard.replay_service import REPLAY_REQUIRED_ENDPOINTS
from f1_pipeline.dashboard.team_radio import has_radio_audio
from f1_pipeline.sources.wikidata import load_reviewed_circuits, meeting_host, reviewed_host_matches

SCHEMA_VERSION = 1
RESULT_COLUMNS = (
    "driver_number", "position", "points", "number_of_laps", "duration_seconds",
    "duration_raw", "gap_to_leader_raw", "dnf", "dns", "dsq",
)


def records(frame: pd.DataFrame, columns: tuple[str, ...]) -> list[dict[str, Any]]:
    return json.loads(frame.reindex(columns=columns).to_json(orient="records", date_format="iso"))


def session_table(key: int, endpoint: str, manifest_dir: Path | None) -> pd.DataFrame:
    try:
        return load_session_bundle(key, (endpoint,), manifest_dir=manifest_dir).frames[endpoint]
    except DashboardDataError:
        return pd.DataFrame()


def index_payload(manifest_dir: Path | None = None) -> dict[str, Any]:
    return {"version": SCHEMA_VERSION, "seasons": available_seasons(manifest_dir)}


def scheduled_status(status: str, end: pd.Timestamp, now: pd.Timestamp) -> str:
    if status in {"cancelled", "postponed"}:
        return status
    return "completed" if end <= now else "scheduled"


def standings(
    catalog: SeasonCatalog, manifest_dir: Path | None, now: pd.Timestamp,
) -> dict[str, Any]:
    result: dict[str, Any] = {}
    calendar = scoring_calendar(catalog.sessions) if catalog.season in SCORING_SEASONS else None
    for championship, endpoint, entry, standings_key, ranges_key, missing_key in (
        ("drivers", "championship_drivers", "driver_number", "driverStandings", "ranges", "rangeMissing"),
        ("constructors", "championship_teams", "team_name", "constructorStandings", "constructorRanges", "constructorRangeMissing"),
    ):
        columns = (entry, "position_current", "points_current", "session_id")
        latest = load_latest_standings(catalog, endpoint, manifest_dir=manifest_dir)
        history = load_standings_history(catalog, endpoint, manifest_dir=manifest_dir)
        result[standings_key] = {
            "rows": records(latest, columns),
            "history": records(history, columns),
        }
        result[ranges_key] = []
        result[missing_key] = []
        if calendar is None:
            continue
        snapshot = load_scoring_standings(catalog, calendar, endpoint, now)
        if snapshot.empty:
            continue
        snapshot_id = snapshot["session_id"].iloc[0]
        cutoff = calendar.loc[calendar["session_id"].eq(snapshot_id), "scheduled_end_utc"].iloc[0]
        later = calendar.loc[calendar["scheduled_end_utc"].gt(cutoff)]
        races = later["session_kind"].eq("race")
        points = remaining_points(championship, int(races.sum()), int((~races).sum()))
        result[ranges_key] = records(
            position_ranges(snapshot, points),
            (entry, "session_id", "points_current", "position_current", "best_position", "worst_position"),
        )
        result[missing_key] = later.loc[later["scheduled_end_utc"].le(now), "session_id"].tolist()
    return result


def season_payload(
    season: int, *, manifest_dir: Path | None = None, public_replay: int | None = None,
) -> dict[str, Any]:
    catalog = load_season_catalog(season, manifest_dir=manifest_dir)
    now = pd.Timestamp.now(tz="UTC")
    sessions = catalog.sessions.loc[catalog.sessions["superseded_by_session_id"].isna()]
    keys = [source_session_key(value) for value in sessions["session_id"]]
    states = load_session_data_states(keys, manifest_dir=manifest_dir)
    coordinates, elevations = load_weekend_weather_metadata(keys, manifest_dir=manifest_dir)
    grid = load_starting_grids(catalog, manifest_dir=manifest_dir)
    grids = {
        session_id: records(rows, ("driver_number", "grid_position"))
        for session_id, rows in grid.groupby("session_id")
    } if not grid.empty else {}
    countries = catalog.countries.set_index("country_id").to_dict("index")
    circuits = catalog.circuits.set_index("circuit_id").to_dict("index")
    reviewed, _ = load_reviewed_circuits()
    team_rows = records(catalog.teams, ("team_name", "team_colour"))
    teams = {
        row["team_name"]: f"#{str(row['team_colour']).lstrip('#')}"
        for row in team_rows
        if row["team_name"] and re.fullmatch(r"[a-fA-F0-9]{6}", str(row["team_colour"]).lstrip("#"))
    }
    drivers = {
        row["driver_number"]: row
        for row in records(catalog.drivers, ("driver_number", "full_name", "name_acronym", "team_name"))
        if row["driver_number"] is not None
    }
    meetings = []
    round_number = 0
    active_meetings = catalog.meetings.loc[catalog.meetings["superseded_by_meeting_id"].isna()]
    for meeting in active_meetings.sort_values("planned_start_utc").itertuples():
        weekend = sessions.loc[sessions["meeting_id"].eq(meeting.meeting_id)].sort_values("scheduled_start_utc")
        if not weekend["session_name"].str.casefold().eq("race").any() and not meeting.is_cancelled:
            continue
        meeting_row = weekend_payload(
            meeting, weekend, states, circuits, countries, coordinates, elevations,
            manifest_dir, public_replay, now, reviewed,
        )
        for session in meeting_row["sessions"]:
            session["grid"] = grids.get(session["id"], [])
        if meeting_row["status"] != "cancelled":
            round_number += 1
            meeting_row["round"] = round_number
        meetings.append(meeting_row)
    for meeting_row in reversed(meetings):
        for session in reversed(meeting_row["sessions"]):
            for number, driver in session["roster"].items():
                drivers.setdefault(number, driver)
    return {
        "version": SCHEMA_VERSION, "season": season, "asOf": now.isoformat(),
        "demo": "demo_data" in catalog.manifest_path.parts,
        "meetings": meetings, "drivers": drivers, "teams": teams,
        **standings(catalog, manifest_dir, now),
    }


def weekend_payload(
    meeting: Any, weekend: pd.DataFrame, states: dict, circuits: dict, countries: dict,
    coordinates: dict[str, tuple[float, float]], elevations: dict[int, float],
    manifest_dir: Path | None, public_replay: int | None, now: pd.Timestamp, reviewed: dict,
) -> dict[str, Any]:
    circuit = circuits.get(meeting.circuit_id, {})
    country = countries.get(meeting.country_id, {})
    meeting_key = source_meeting_key(meeting.meeting_id)
    circuit_key = circuit.get("source_circuit_key")
    host = meeting_host(meeting_key, circuit_key)
    country_name, country_code = host or (country.get("country_name"), country.get("country_code"))
    mapping = reviewed.get(circuit_key)
    location_conflict = bool(mapping and country_name and not reviewed_host_matches(mapping, country_name))
    lat, lon = circuit.get("reference_latitude"), circuit.get("reference_longitude")
    if pd.isna(lat) or pd.isna(lon):
        lat, lon = coordinates.get(meeting.circuit_id, (None, None))
    if location_conflict:
        lat, lon = None, None
    session_rows = []
    elevation = None
    for session in weekend.itertuples():
        key = source_session_key(session.session_id)
        state = states[key]
        result = session_table(key, "session_result", manifest_dir) if state.loaded else pd.DataFrame()
        roster = session_table(key, "drivers", manifest_dir) if state.loaded else pd.DataFrame()
        rosters = {
            row["driver_number"]: row
            for row in records(roster, ("driver_number", "full_name", "name_acronym", "team_name"))
        }
        pits = session_table(key, "pit", manifest_dir) if "pit" in state.endpoints else pd.DataFrame()
        conditions = None
        temperature = None
        if not result.empty:
            evidence = [session_table(key, name, manifest_dir) for name in ("weather", "stints", "race_control")]
            if any(not frame.empty for frame in evidence):
                conditions, temperature = session_conditions(*evidence)
        if not location_conflict and key in elevations and (elevation is None or session.session_name == "Race"):
            elevation = elevations[key]
        if not pits.empty:
            pits = pits.loc[pd.to_numeric(pits["stop_duration_seconds"], errors="coerce").gt(0)]
        replay_ready = any(set(REPLAY_REQUIRED_ENDPOINTS) <= available for available in state.raw_endpoint_sets)
        cancelled = bool(session.is_cancelled) or session.status == "cancelled"
        start = pd.to_datetime(session.scheduled_start_utc, utc=True, errors="coerce")
        end = pd.to_datetime(session.scheduled_end_utc, utc=True, errors="coerce")
        status = "cancelled" if cancelled and session.status != "postponed" else session.status
        session_rows.append({
            "id": session.session_id, "key": key, "name": session.session_name, "type": session.session_type,
            "start": start.isoformat() if pd.notna(start) else None,
            "end": end.isoformat() if pd.notna(end) else None,
            "status": scheduled_status(status, end, now),
            "dataStatus": state.status if state.loaded else "unavailable",
            "canLoad": not cancelled and session.status != "postponed" and bool(end <= now),
            "replay": replay_ready if manifest_dir is None else replay_ready and key == public_replay,
            **({"radio": has_radio_audio(key, now)} if manifest_dir is None else {}),
            "condition": conditions, "airTemperature": temperature,
            "roster": rosters, "results": records(result, RESULT_COLUMNS),
            "pits": records(pits, ("driver_number", "lap_number", "stop_duration_seconds")),
        })
    meeting_end = pd.to_datetime(meeting.planned_end_utc, utc=True, errors="coerce")
    clean = pd.DataFrame([{
        "id": meeting.meeting_id, "key": meeting_key,
        "name": "Bahrain Grand Prix in Malaysia" if host else meeting.meeting_name,
        "country": country_name, "countryCode": country_code, "circuit": circuit.get("circuit_name"),
        "location": circuit.get("location"), "circuitId": meeting.circuit_id, "locationConflict": location_conflict,
        "start": meeting.planned_start_utc, "end": meeting.planned_end_utc,
        "lat": lat, "lon": lon,
        "elevation": elevation, "lengthKm": circuit.get("length_km"),
        "status": scheduled_status(meeting.status, meeting_end, now),
    }])
    return {**records(clean, tuple(clean.columns))[0], "sessions": session_rows}
