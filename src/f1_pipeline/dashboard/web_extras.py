from __future__ import annotations

import pandas as pd

from f1_pipeline.analysis.f1_5 import championship_standings, score_results
from f1_pipeline.analysis.qualifying_prediction import compare_prediction_models
from f1_pipeline.analysis.teammate_comparison import driver_comparison_metrics
from f1_pipeline.dashboard.forecast_display import interpolate_forecast
from f1_pipeline.dashboard.read_models import (
    DashboardDataError, load_f1_5_season, load_forecast, load_qualifying_prediction,
    load_season_catalog, source_session_key,
)
from f1_pipeline.dashboard.team_radio import _clips, _time, _transcript
from f1_pipeline.dashboard.web_data import records, season_payload, session_table
from f1_pipeline.job_runner import read_job_progress
from f1_pipeline.sources.team_radio import radio_audio_path


def prediction_payload(key: int) -> dict:
    prediction = load_qualifying_prediction(key)
    if prediction is None:
        return {"rows": [], "metrics": [], "status": "unavailable"}
    comparison, metrics = compare_prediction_models(prediction.rows, session_table(key, "session_result", None))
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


def weekend_weather(season: int, meeting: int) -> dict:
    catalog = load_season_catalog(season)
    sessions = catalog.sessions.loc[
        catalog.sessions["meeting_id"].eq(f"openf1:meeting:{meeting}")
        & catalog.sessions["superseded_by_session_id"].isna() & ~catalog.sessions["is_cancelled"]
    ].sort_values("scheduled_start_utc")
    forecasts = []
    for session in sessions.itertuples():
        try:
            frame = load_forecast(source_session_key(session.session_id))
        except DashboardDataError:
            continue
        if not frame.empty:
            forecasts.append(frame)
    snapshots = pd.concat(forecasts, ignore_index=True) if forecasts else pd.DataFrame()
    rows = []
    for session in sessions.itertuples():
        start = pd.to_datetime(session.scheduled_start_utc, utc=True, errors="coerce")
        point = None
        if pd.notna(start) and {"available_at", "valid_time", "snapshot_id"}.issubset(snapshots.columns):
            available = pd.to_datetime(snapshots["available_at"], utc=True, errors="coerce")
            eligible = snapshots.assign(release=available).loc[available.le(min(start, pd.Timestamp.now(tz="UTC")))]
            for _, group in reversed(list(eligible.sort_values("release").groupby("snapshot_id", sort=False))):
                point = interpolate_forecast(group.drop_duplicates("valid_time"), start)
                if point is not None:
                    break
        rows.append({"session": session.session_name, "start": start.isoformat() if pd.notna(start) else None, "forecast": point})
    return {"rows": rows}


def radio_archive(key: int) -> dict:
    now = pd.Timestamp.now(tz="UTC")
    roster = session_table(key, "drivers", None)
    return {"clips": [
        {
            "key": path.name.split(".")[0], "driver": clip["driver_number"], "name": clip["name"],
            "team": clip["team"], "time": clip["event_time"], "audio": clip["status"] == "available",
            "transcript": _transcript(path, clip, now, archive=True).get("text"),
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


def f15_payload(season: int, teams: list[str] | None, drivers: list[int]) -> dict:
    from f1_pipeline.dashboard.f1_5_results import COMMUNITY_EXCLUSIONS

    catalog = load_season_catalog(season)
    data = load_f1_5_season(catalog)
    team_options = sorted(set(catalog.teams["team_name"].dropna()) | set(data.results["team_name"].dropna()))
    defaults = [team for team in COMMUNITY_EXCLUSIONS.get(season, ()) if team in team_options]
    excluded = defaults if teams is None else teams
    scored = score_results(data.results, set(excluded), set(drivers))
    return {
        "teams": team_options, "defaults": defaults, "excluded": excluded,
        "drivers": records(
            pd.concat([catalog.drivers, data.results]).dropna(subset=["driver_number", "full_name"])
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


def teammate_metrics(season: int, first: int, second: int, team: str) -> dict:
    data = season_payload(season)
    groups: dict[str, list[dict]] = {"race": [], "qualifying": []}
    for meeting in data["meetings"]:
        for session in meeting["sessions"]:
            name = session["name"].casefold()
            kind = "race" if name in {"race", "sprint"} else "qualifying" if "qualifying" in name or "shootout" in name else None
            if kind is None:
                continue
            for result in session["results"]:
                driver = result["driver_number"]
                if driver not in (first, second) or session["roster"].get(driver, {}).get("team_name") != team:
                    continue
                groups[kind].append({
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
