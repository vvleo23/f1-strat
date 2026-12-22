from __future__ import annotations

import argparse
import json
import os
from collections.abc import Callable
from pathlib import Path

import pandas as pd

from f1_pipeline.analysis.championship_positions import scoring_calendar
from f1_pipeline.dashboard.read_models import (
    DashboardDataError, MANIFEST_DIR, SeasonCatalog, load_season_catalog, source_meeting_key, source_session_key,
)
from f1_pipeline.dashboard.web_data import season_payload
from f1_pipeline.dashboard.web_extras import f15_payload, teammate_metrics, weekend_weather
from f1_pipeline.persistence import atomic_json
from f1_pipeline.planning import SessionPlanningError
from f1_pipeline.settings import PROJECT_ROOT
from f1_pipeline.sources.openf1 import OpenF1Client
from f1_pipeline.sources.openf1_weekend import ingest_weekend
from f1_pipeline.sources.weekend_weather_pipeline import (
    WeekendWeatherPipelineError, _load_master_outputs, run_weekend_weather_pipeline,
)


def backfill(
    season: int, select_sessions: Callable[[SeasonCatalog, pd.Timestamp], dict[int, list[int]]] | None = None,
    *, client: OpenF1Client | None = None, outputs: dict[str, Path] | None = None,
) -> None:
    client = client or OpenF1Client()
    outputs = outputs if outputs is not None else _load_master_outputs(season, True, client)
    catalog = load_season_catalog(season, manifest_dir=MANIFEST_DIR)
    meetings = catalog.meetings.loc[
        catalog.meetings["superseded_by_meeting_id"].isna()
        & ~catalog.meetings["status"].isin(("cancelled", "postponed"))
    ].sort_values("planned_start_utc")
    cutoff = pd.Timestamp.now(tz="UTC")
    selected = select_sessions(catalog, cutoff) if select_sessions else None
    for meeting in meetings.itertuples():
        key = source_meeting_key(meeting.meeting_id)
        end = pd.to_datetime(meeting.planned_end_utc, utc=True, errors="coerce")
        if selected is not None and key not in selected:
            continue
        if selected is None and (pd.isna(end) or end > cutoff):
            print(f"Meeting {key}: its scheduled end has not been reached.", flush=True)
            continue
        try:
            manifest, _ = run_weekend_weather_pipeline(
                season=season, meeting_key=key, decision_time=cutoff.isoformat(), purpose="season_archive",
                session_keys=selected[key] if selected is not None else None,
                master_loader=lambda _season, _refresh: outputs,
                weekend_loader=lambda sessions, **options: ingest_weekend(sessions, client=client, **options),
            )
        except (SessionPlanningError, WeekendWeatherPipelineError) as error:
            print(f"Meeting {key}: {error}", flush=True)
            continue
        print(f"Meeting {key}: {manifest['status']}", flush=True)
        jobs = manifest["jobs"]
        for source, job in jobs.items():
            if job["status"] in {"partial", "unavailable"}:
                print(f"  {source}: {job['status']}", flush=True)
            for session in job.get("sessions", []) if source == "openf1_weekend_facts" else []:
                for endpoint, result in session["endpoints"].items():
                    if result["status"] in {"partial", "unavailable"}:
                        print(f"  Session {session['session_key']} · {endpoint}: {result['status']}", flush=True)


def validate_archive(data: dict, scoring: pd.DataFrame | None, expected: dict) -> dict:
    if scoring is None or scoring.empty:
        raise DashboardDataError("No verified scoring calendar is available.")
    sessions = {row["id"]: row for meeting in data["meetings"] for row in meeting["sessions"]}
    missing = []
    for row in scoring.itertuples():
        if not scoring_result_available(sessions.get(row.session_id, {})):
            missing.append(source_session_key(row.session_id))
    races = scoring.loc[scoring["session_kind"].eq("race")]
    final = scoring.sort_values("scheduled_end_utc").iloc[-1]["session_id"]
    errors = []
    if len(races) != expected["race_count"] or source_session_key(final) != expected["final_session"]:
        errors.append("The calendar does not match the reviewed race count and season finale.")
    if missing:
        errors.append("Missing or invalid scoring results: " + ", ".join(map(str, missing)))
    for key, reference in (("driverStandings", "drivers"), ("constructorStandings", "constructors")):
        rows = data[key]["rows"]
        actual = [
            [
                data["drivers"].get(row["driver_number"], {}).get("name_acronym") if reference == "drivers" else row["team_name"],
                row["points_current"],
            ]
            for row in sorted(rows, key=lambda row: row["position_current"])
        ]
        ranks = sorted(row["position_current"] for row in rows)
        if actual != expected[reference] or ranks != list(range(1, len(rows) + 1)) or any(row["session_id"] != final for row in rows):
            errors.append(f"The {reference} standings do not match the reviewed season finale.")
    coverage = {"scoringAvailable": len(scoring) - len(missing), "scoringTotal": len(scoring), "missingScoring": missing, "errors": errors}
    print(json.dumps(coverage), flush=True)
    if summary := os.getenv("GITHUB_STEP_SUMMARY"):
        with Path(summary).open("a", encoding="utf-8") as file:
            file.write(f"### Season coverage\n\n{coverage['scoringAvailable']}/{coverage['scoringTotal']} scoring sessions.\n\n")
            for error in errors:
                file.write(f"- {error}\n")
    if errors:
        raise DashboardDataError(" ".join(errors))
    return coverage


def scoring_result_available(session: dict) -> bool:
    results = session.get("results", [])
    numbers = {result["driver_number"] for result in results if result["driver_number"] is not None}
    winners = [result for result in results if result["position"] == 1 and not (result["dns"] or result["dsq"])]
    return len(results) == len(numbers) and len(winners) == 1 and winners[0]["points"] is not None


def write_extras(output: Path, data: dict, manifest_dir: Path, *, weather: dict | None = None) -> None:
    season = data["season"]
    pairs = set()
    for meeting in data["meetings"]:
        atomic_json(
            weather[meeting["key"]] if weather is not None else weekend_weather(
                season, meeting["key"], manifest_dir=manifest_dir, meeting_data=meeting, public=True,
            ),
            output / f"weather/{season}/{meeting['key']}.json",
        )
        for session in meeting["sessions"]:
            by_team = {}
            for result in session["results"]:
                number = result["driver_number"]
                team = (session["roster"].get(number) or session["roster"].get(str(number), {})).get("team_name")
                if team:
                    by_team.setdefault(team, []).append(number)
            for team, numbers in by_team.items():
                if len(numbers) == 2:
                    first, second = sorted(numbers)
                    pairs.add((team, first, second))
    metrics = {}
    for team, first, second in sorted(pairs):
        for kind in ("race", "qualifying"):
            for format in ("combined", "grand-prix", "sprint"):
                key = f"{team}:{first}:{second}:{kind}:{format}"
                metrics[key] = teammate_metrics(season, first, second, team, kind, format, data=data)["rows"]
    atomic_json(metrics, output / f"teammates/{season}.json")
    atomic_json(f15_payload(
        season, None, [], manifest_dir=manifest_dir, export=True,
        snapshot=data if weather is not None else None,
    ), output / f"f1-5/{season}.json")


def export_archive(season: int, output: Path) -> None:
    reference = PROJECT_ROOT / "config" / f"season_archive_{season}.json"
    if not reference.is_file():
        raise DashboardDataError(f"No reviewed season archive reference for {season}.")
    expected = json.loads(reference.read_text(encoding="utf-8"))
    data = season_payload(season, manifest_dir=MANIFEST_DIR)
    catalog = load_season_catalog(season, manifest_dir=MANIFEST_DIR)
    data["archive"] = validate_archive(data, scoring_calendar(catalog.sessions), expected)
    write_extras(output, data, MANIFEST_DIR)
    atomic_json(data, output / f"season/{season}.json")
    atomic_json({"version": 1, "seasons": [season]}, output / "index.json")


def verify_export(season: int, output: Path) -> None:
    index = json.loads((output / "index.json").read_text(encoding="utf-8"))
    data = json.loads((output / f"season/{season}.json").read_text(encoding="utf-8"))
    coverage = data.get("archive", {})
    if (
        index != {"version": 1, "seasons": [season]} or data["season"] != season
        or coverage.get("errors") != [] or coverage.get("scoringAvailable", 0) <= 0
        or coverage.get("scoringAvailable") != coverage.get("scoringTotal")
    ):
        raise DashboardDataError("The static export does not contain a verified season archive.")
    paths = [f"weather/{season}/{meeting['key']}.json" for meeting in data["meetings"]]
    paths.extend((f"teammates/{season}.json", f"f1-5/{season}.json"))
    if any(not (output / path).is_file() for path in paths):
        raise DashboardDataError("The static export is missing season analysis files.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Build a validated static season archive.")
    parser.add_argument("--season", type=int, default=2026)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--backfill", action="store_true")
    mode.add_argument("--verify-export", action="store_true")
    parser.add_argument("--export", type=Path, required=True)
    args = parser.parse_args()
    if args.verify_export:
        verify_export(args.season, args.export)
        return
    if args.backfill:
        backfill(args.season)
    export_archive(args.season, args.export)


if __name__ == "__main__":
    main()
