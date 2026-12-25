from __future__ import annotations

from pathlib import Path

import pandas as pd

from f1_pipeline.analysis.f1_5 import POINTS_BY_SESSION, championship_standings, score_results
from f1_pipeline.analysis.qualifying_prediction import compare_prediction_models
from f1_pipeline.analysis.teammate_comparison import driver_comparison_metrics
from f1_pipeline.dashboard.forecast_display import interpolate_forecast
from f1_pipeline.dashboard.read_models import (
    DashboardDataError, F15SeasonData, load_f1_5_season, load_forecast, load_qualifying_prediction,
    load_season_catalog,
)
from f1_pipeline.dashboard.team_radio import _clips, _time, _transcript
from f1_pipeline.dashboard.web_data import records, season_payload, session_table
from f1_pipeline.job_runner import read_job_progress
from f1_pipeline.sources.team_radio import radio_audio_path, radio_recording_url


def prediction_payload(key: int, *, calculation_dir: Path | None = None, include_actual: bool = True) -> dict:
    prediction = load_qualifying_prediction(key, manifest_dir=calculation_dir)
    if prediction is None:
        return {"rows": [], "metrics": [], "status": "unavailable"}
    actual = session_table(key, "session_result", None) if include_actual else pd.DataFrame()
    comparison, metrics = compare_prediction_models(prediction.rows, actual)
    return {
        "rows": records(comparison, (
            "driver_number", "name_acronym", "team_name", "actual_position", "baseline_position",
            "predicted_position", "baseline_position_error", "complex_position_error", "closer_model",
            "top_15_probability", "top_10_probability", "top_5_probability", "baseline_lap_seconds",
            "projected_lap_seconds", "projected_gap_seconds", "evidence_count", "row_status",
        )),
        "metrics": records(metrics, ("model", "driver_count", "position_mae", "spearman", "top_5_overlap")),
        "decisionTime": prediction.snapshot.get("decision_time"),
        "status": prediction.snapshot.get("status", "unavailable"),
        "reasons": prediction.snapshot.get("diagnostics", {}).get("reasons", []),
    }


def weekend_weather(
    season: int, meeting: int, *, manifest_dir: Path | None = None, meeting_data: dict | None = None, public: bool = False,
) -> dict:
    if meeting_data is None:
        meeting_data = next((row for row in season_payload(season)["meetings"] if row["key"] == meeting), {})
    sessions = [row for row in meeting_data.get("sessions", []) if row["status"] != "cancelled"]
    forecasts = []
    for session in sessions if not meeting_data.get("locationConflict") else []:
        try:
            frame = load_forecast(session["key"], manifest_dir=manifest_dir)
        except DashboardDataError:
            continue
        if public and not frame.empty:
            frame = frame.loc[frame["availability_basis"].isin(("observed_capture", "provider_publication_timestamp"))] if "availability_basis" in frame else frame.iloc[:0]
        if not frame.empty:
            forecasts.append(frame)
    snapshots = pd.concat(forecasts, ignore_index=True) if forecasts else pd.DataFrame()
    rows = []
    for session in sessions:
        start = pd.to_datetime(session["start"], utc=True, errors="coerce")
        end = pd.to_datetime(session["end"], utc=True, errors="coerce")
        observations = session_table(session["key"], "weather", manifest_dir)
        observation = None
        if not observations.empty and "event_time" in observations:
            times = pd.to_datetime(observations["event_time"], utc=True, errors="coerce")
            first = observations.loc[times.between(start, end)].sort_values("event_time").head(1)
            sample = records(first, ("event_time", "air_temperature", "track_temperature", "rainfall"))
            observation = sample[0] if sample else None
        point = None
        if pd.notna(start) and {"available_at", "valid_time", "snapshot_id"}.issubset(snapshots.columns):
            available = pd.to_datetime(snapshots["available_at"], utc=True, errors="coerce")
            eligible = snapshots.assign(release=available).loc[available.le(min(start, pd.Timestamp.now(tz="UTC")))]
            for _, group in reversed(list(eligible.sort_values("release").groupby("snapshot_id", sort=False))):
                point = interpolate_forecast(group.drop_duplicates("valid_time"), start)
                if point is not None:
                    break
        rows.append({"key": session["key"], "session": session["name"], "start": session["start"], "forecast": point, "observed": observation})
    return {"rows": rows}


def radio_archive(key: int, *, include_source: bool = False) -> dict:
    now = pd.Timestamp.now(tz="UTC")
    roster = session_table(key, "drivers", None)
    return {"clips": [
        {
            "key": path.name.split(".")[0], "driver": clip["driver_number"], "name": clip["name"],
            "team": clip["team"], "time": clip["event_time"], "audio": clip["status"] == "available",
            "transcript": _transcript(path, clip, now, archive=True).get("text"),
            **({"sourceUrl": radio_recording_url(clip.get("recording_url"))} if include_source else {}),
        }
        for path, clip in _clips(key, roster)
        if (checked := _time(clip.get("checked_at"))) is not None and checked <= now
    ]}


def radio_audio(key: int, clip_key: str) -> bytes | None:
    for path, clip in _clips(key, session_table(key, "drivers", None)):
        if path.name != f"{clip_key}.clip.json":
            continue
        audio = radio_audio_path(path, clip)
        if audio:
            return audio.read_bytes()
    return None


def _f15_snapshot_data(snapshot: dict) -> F15SeasonData:
    sessions, results = [], []
    for meeting in snapshot["meetings"]:
        for session in meeting["sessions"]:
            kind = session["name"].casefold()
            if kind not in {"race", "sprint"} or session["status"] != "completed":
                continue
            official = session["results"]
            roster = {str(number): driver for number, driver in session["roster"].items()}
            usable = (
                bool(official)
                and len({row["driver_number"] for row in official}) == len(official)
                and all(roster.get(str(row["driver_number"]), {}).get("team_name") for row in official)
            )
            sessions.append({
                "session_id": session["id"], "meeting_id": meeting["id"], "session_name": session["name"],
                "session_kind": kind, "data_status": session["dataStatus"] if usable else "unavailable",
            })
            if usable:
                results.extend({
                    **row, **roster[str(row["driver_number"])], "session_id": session["id"], "session_kind": kind,
                } for row in official)
    return F15SeasonData(pd.DataFrame(sessions), pd.DataFrame(results, columns=[
        "session_id", "session_kind", "driver_number", "full_name", "team_name", "position", "dnf", "dns", "dsq",
    ]))


def f15_payload(
    season: int, teams: list[str] | None, drivers: list[int], *,
    manifest_dir: Path | None = None, export: bool = False, snapshot: dict | None = None,
) -> dict:
    from f1_pipeline.dashboard.f1_5_results import COMMUNITY_EXCLUSIONS

    if snapshot is None:
        catalog = load_season_catalog(season, manifest_dir=manifest_dir)
        data = load_f1_5_season(catalog, manifest_dir=manifest_dir)
        drivers_table = catalog.drivers
        teams_table = catalog.teams["team_name"].dropna()
    else:
        data = _f15_snapshot_data(snapshot)
        drivers_table = pd.DataFrame(snapshot["drivers"].values())
        teams_table = snapshot["teams"]
    team_options = sorted(set(teams_table) | set(data.results["team_name"].dropna()))
    defaults = [team for team in COMMUNITY_EXCLUSIONS.get(season, ()) if team in team_options]
    excluded = defaults if teams is None else teams
    scored = score_results(data.results, set(excluded), set(drivers))
    payload = {
        "teams": team_options, "defaults": defaults, "excluded": excluded,
        "drivers": records(
            pd.concat([drivers_table, data.results]).dropna(subset=["driver_number", "full_name"])
            .drop_duplicates("driver_number", keep="last").sort_values("full_name"),
            ("driver_number", "full_name"),
        ),
        "sessions": records(data.sessions, ("session_id", "meeting_id", "session_name", "session_kind", "data_status")),
        "driverStandings": records(championship_standings(scored, "driver_number"), ("rank", "driver_number", "f1_5_points")),
        "constructorStandings": records(championship_standings(scored, "team_name"), ("rank", "team_name", "f1_5_points")),
        "results": records(scored, (
            "session_id", "driver_number", "full_name", "team_name", "position",
            "f1_5_position", "f1_5_points", "result_status",
        )),
    }
    if export:
        payload["pointsBySession"] = POINTS_BY_SESSION
        payload["scoringResults"] = records(data.results, (
            "session_id", "session_kind", "driver_number", "full_name", "team_name", "position", "dnf", "dns", "dsq",
        ))
    return payload


def activity_payload(season: int) -> dict:
    from f1_pipeline.dashboard.admin_panel import (
        COVERAGE_SOURCES, _data_size_bytes, collect_pipeline_activity, is_stalled, season_coverage,
    )
    from f1_pipeline.settings import CURATED_DATA_DIR

    activity = collect_pipeline_activity(limit=300)
    coverage = season_coverage(season)
    progress = {}
    for entry in activity:
        if entry.kind == "Dashboard job" and entry.status == "running":
            identifier = entry.path.stem.removeprefix("job_")
            events = read_job_progress(identifier)
            progress[identifier] = {
                "name": entry.label, "status": "stalled" if is_stalled(entry, events, pd.Timestamp.now(tz="UTC")) else entry.status,
                "events": events[-80:],
            }
    return {
        "activity": [
            {"kind": entry.kind, "name": entry.label, "status": entry.status, "time": entry.timestamp.isoformat()}
            for entry in activity
        ],
        "coverage": records(coverage, ("weekend", "date", "overall", "sessions_ok", "sessions_total", *(key for key, _ in COVERAGE_SOURCES))),
        "progress": progress,
        "bytesOnDisk": _data_size_bytes(str(CURATED_DATA_DIR.parent)),
        "activeRows": sum(
            event["row_count"] for job in progress.values() if job["status"] == "running"
            for event in job["events"] if isinstance(event.get("row_count"), int)
        ),
    }


def teammate_metrics(
    season: int, first: int, second: int, team: str, kind: str = "all", format: str = "combined", *, data: dict | None = None,
) -> dict:
    if kind not in {"all", "race", "qualifying"} or format not in {"combined", "grand-prix", "sprint"}:
        raise ValueError("Invalid teammate comparison filters.")
    if data is None:
        data = season_payload(season)
    groups: dict[str, list[dict]] = {"race": [], "qualifying": []}
    for meeting in data["meetings"]:
        for session in meeting["sessions"]:
            name = session["name"].casefold()
            session_kind = "race" if name in {"race", "sprint"} else "qualifying" if "qualifying" in name or "shootout" in name else None
            sprint = "sprint" in name
            if session_kind is None or kind not in {"all", session_kind}:
                continue
            if (format == "sprint" and not sprint) or (format == "grand-prix" and sprint):
                continue
            roster = {str(number): driver for number, driver in session["roster"].items()}
            results = [row for row in session["results"] if roster.get(str(row["driver_number"]), {}).get("team_name") == team]
            if {row["driver_number"] for row in results} != {first, second} or len(results) != 2 or all(row["position"] is None for row in results):
                continue
            for result in results:
                groups[session_kind].append({
                    **result, "session_id": session["id"], "condition": session["condition"],
                    "air_temperature": session["airTemperature"], "circuit_name": meeting["circuit"],
                })
    columns = ("session_id", "driver_number", "position", "points", "condition", "dnf", "air_temperature", "circuit_name")
    races, quali = (pd.DataFrame(groups[kind]).reindex(columns=columns) for kind in ("race", "qualifying"))
    metrics = pd.concat({
        "first": driver_comparison_metrics(races, quali, first),
        "second": driver_comparison_metrics(races, quali, second),
    }, axis=1)
    return {"rows": [
        {"metric": name, "first": row["first"].to_dict(), "second": row["second"].to_dict()}
        for name, row in metrics.iterrows()
    ]}
