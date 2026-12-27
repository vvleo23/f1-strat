from __future__ import annotations

import argparse
from collections.abc import Collection
from copy import deepcopy
import json
import os
from pathlib import Path

import pandas as pd

from f1_pipeline.analysis.championship_positions import scoring_calendar
from f1_pipeline.dashboard.read_models import (
    DashboardDataError, MANIFEST_DIR, SeasonCatalog, load_season_catalog, source_meeting_key, source_session_key,
)
from f1_pipeline.dashboard.season_archive import backfill, scoring_result_available, validate_archive, verify_export, write_extras
from f1_pipeline.dashboard.season_media import (
    JOB_ERRORS, capture_forecast, import_replay_seed, may_attempt, next_attempt, publish_prediction, publish_radio,
    publish_replay, read_json, record_job, remove_radio_exports,
)
from f1_pipeline.dashboard.web_data import season_payload
from f1_pipeline.dashboard.web_extras import weekend_weather
from f1_pipeline.master_data import MasterDataError
from f1_pipeline.persistence import atomic_json
from f1_pipeline.settings import PROJECT_ROOT
from f1_pipeline.sources.openf1 import OpenF1Client, OpenF1Error
from f1_pipeline.sources.openf1_weekend import OpenF1WeekendError, ingest_weekend, normalize_session_type
from f1_pipeline.sources.weekend_weather_pipeline import _enrich_circuit, _load_master_outputs, run_weekend_weather_pipeline
from f1_pipeline.sources.wikidata import WikidataError, load_circuit_reference, load_reviewed_circuits


def _sessions(data: dict) -> dict:
    return {row["id"]: row for meeting in data.get("meetings", []) for row in meeting["sessions"]}


def missing_circuit_references(calendar: dict, previous: dict, reviewed: Collection[int]) -> list[tuple[dict, int]]:
    pending = {f"openf1:circuit:{key}": key for key in reviewed}
    for snapshot in (calendar, previous):
        for meeting in snapshot.get("meetings", []):
            if meeting["lat"] is not None and meeting["lon"] is not None and not meeting.get("locationConflict"):
                pending.pop(meeting["circuitId"], None)
    targets = []
    for meeting in calendar["meetings"]:
        if meeting.get("locationConflict"):
            continue
        key = pending.pop(meeting["circuitId"], None)
        if key is not None:
            targets.append((meeting, key))
    return targets


def has_prediction(output: Path, session: dict) -> bool:
    prediction = read_json(output / f"prediction/{session['key']}.json", {})
    cutoff = pd.to_datetime(prediction.get("decisionTime"), utc=True, errors="coerce")
    start = pd.to_datetime(session["start"], utc=True, errors="coerce")
    return bool(pd.notna(cutoff) and pd.notna(start) and cutoff < start and prediction.get("rows"))


def _eligible_sessions(catalog: SeasonCatalog, now: pd.Timestamp, public_session_ids: Collection[str]) -> pd.DataFrame:
    sessions = catalog.sessions
    ends = pd.to_datetime(sessions["scheduled_end_utc"], utc=True, errors="coerce")
    return sessions.loc[
        sessions["session_id"].isin(public_session_ids)
        & sessions["superseded_by_session_id"].isna() & ~sessions["is_cancelled"]
        & ~sessions["status"].isin(("cancelled", "postponed"))
        & ends.le(now - pd.Timedelta(hours=1))
    ]


def session_kind(row: dict) -> str:
    try:
        return normalize_session_type(row["type"], row["name"])
    except OpenF1WeekendError:
        return ""


def pre_qualifying_training(target: dict, sessions: list[dict], now: pd.Timestamp) -> dict | None:
    if session_kind(target) not in {"qualifying", "sprint_qualifying"}:
        return None
    if now >= pd.Timestamp(target["start"]):
        return None
    candidates = [
        row for row in sessions if row["end"] and row["status"] not in {"cancelled", "postponed"}
        and session_kind(row) == "practice"
        and pd.Timestamp(row["end"]) <= now - pd.Timedelta(minutes=30)
    ]
    return max(candidates, key=lambda row: pd.Timestamp(row["end"]), default=None)


def pending_sessions(
    catalog: SeasonCatalog, now: pd.Timestamp, previous: dict, *, public_session_ids: Collection[str],
) -> dict[int, list[int]]:
    stored = _sessions(previous)
    standings = [
        {row["session_id"] for row in previous.get(key, {}).get("history", [])}
        for key in ("driverStandings", "constructorStandings")
    ]
    pending: dict[int, list[int]] = {}
    eligible = _eligible_sessions(catalog, now, public_session_ids)
    scoring_sessions = eligible.loc[eligible["session_name"].str.casefold().isin(("race", "sprint"))]
    latest = None if scoring_sessions.empty else scoring_sessions.sort_values("scheduled_end_utc").iloc[-1]["session_id"]
    for row in eligible.itertuples():
        old = stored.get(row.session_id, {})
        name = row.session_name.casefold()
        scoring = name in {"race", "sprint"}
        if (
            not old.get("roster") or old.get("dataStatus") == "unavailable"
            or not old.get("results")
            or (scoring and not scoring_result_available(old))
            or (row.session_id == latest and any(row.session_id not in known for known in standings))
        ):
            pending.setdefault(source_meeting_key(row.meeting_id), []).append(source_session_key(row.session_id))
    return pending


def _standing_groups(data: dict, key: str, entry: str) -> dict[str, list[dict]]:
    groups: dict[str, list[dict]] = {}
    table = data[key]
    for row in table["history"]:
        groups.setdefault(row["session_id"], []).append(row)
    for row in table["rows"]:
        if row["session_id"] not in groups:
            groups[row["session_id"]] = [item for item in table["rows"] if item["session_id"] == row["session_id"]]
    return {
        session: rows for session, rows in groups.items()
        if None not in {row[entry] for row in rows}
        and len({row[entry] for row in rows}) == len(rows)
        and all(row["points_current"] is not None for row in rows)
        and {row["position_current"] for row in rows} == set(range(1, len(rows) + 1))
    }


def fill_circuit_metadata(source: dict, target: dict) -> None:
    source_meetings = {row["key"]: row for row in source.get("meetings", [])}
    for meeting in target["meetings"]:
        other = source_meetings.get(meeting["key"])
        if (other is None or meeting.get("locationConflict") or other.get("locationConflict")
                or meeting.get("circuitId") != other.get("circuitId") or meeting.get("country") != other.get("country")):
            continue
        coordinates = (other["lat"], other["lon"])
        if None in coordinates:
            continue
        if meeting["lat"] is None or meeting["lon"] is None:
            meeting["lat"], meeting["lon"] = coordinates
        if meeting.get("elevation") is None and (meeting["lat"], meeting["lon"]) == coordinates:
            meeting["elevation"] = other.get("elevation")


def keep_verified_archive(previous: dict, refreshed: dict) -> dict:
    archive = deepcopy(previous)
    fill_circuit_metadata(refreshed, archive)
    refreshed_sessions = _sessions(refreshed)
    for identity, saved in _sessions(archive).items():
        row = refreshed_sessions.get(identity)
        if row is not None:
            saved.update({field: row[field] for field in ("replay", "replayFormat", "prediction", "radio") if field in row})
    return archive


def merge_snapshot(previous: dict, current: dict) -> None:
    fresh_sessions = _sessions(current)
    old_sessions = _sessions(previous)
    for identity, old in old_sessions.items():
        row = fresh_sessions.get(identity)
        if row is None or row["status"] in {"cancelled", "postponed"}:
            if old["results"]:
                raise DashboardDataError(f"The refreshed calendar omitted recorded session {identity}.")
            continue
        old_results = {result["driver_number"] for result in old["results"]}
        new_results = {result["driver_number"] for result in row["results"]}
        if old_results and not old_results <= new_results:
            row["results"] = old["results"]
        if old["name"] in {"Race", "Sprint"} and scoring_result_available(old) and not scoring_result_available(row):
            row["results"] = old["results"]
        for field in ("grid", "pits"):
            if not row.get(field):
                row[field] = old.get(field, [])
        for field in ("condition", "airTemperature"):
            if row.get(field) is None:
                row[field] = old.get(field)
        row["roster"] = old["roster"] | row["roster"]
        if row["dataStatus"] == "unavailable":
            row["dataStatus"] = old["dataStatus"]
    fill_circuit_metadata(previous, current)
    current["drivers"] = previous.get("drivers", {}) | current["drivers"]
    current["teams"] = previous.get("teams", {}) | current["teams"]
    ends = {identity: row["end"] or "" for identity, row in fresh_sessions.items()}
    for key, entry in (("driverStandings", "driver_number"), ("constructorStandings", "team_name")):
        groups = _standing_groups(previous, key, entry) if previous else {}
        incoming = _standing_groups(current, key, entry)
        for identity in sorted(incoming.keys() & ends.keys(), key=ends.__getitem__):
            rows = incoming[identity]
            prior_size = max((len(group) for sid, group in groups.items() if sid in ends and ends[sid] <= ends[identity]), default=0)
            if len(rows) >= prior_size and {row[entry] for row in groups.get(identity, [])} <= {row[entry] for row in rows}:
                groups[identity] = rows
        ordered = [groups[identity] for identity in sorted(groups.keys() & ends.keys(), key=ends.__getitem__)]
        current[key] = {"rows": ordered[-1] if ordered else [], "history": [row for rows in ordered for row in rows]}


def _merge_weather(root: Path, season: int, meeting: dict, previous: dict) -> tuple[dict, bool]:
    key = meeting["key"]
    stored = read_json(root / f"weather/{season}/{key}.json", {"rows": []})
    current = weekend_weather(season, key, manifest_dir=MANIFEST_DIR, meeting_data=meeting, public=True)
    same_circuit = previous and meeting["circuitId"] == previous["circuitId"]
    same_coordinates = same_circuit and (meeting["lat"], meeting["lon"]) == (previous["lat"], previous["lon"])
    index = {(row["key"], row["start"]): row for row in stored["rows"]} if same_circuit else {}
    for row in current["rows"]:
        old = index.get((row["key"], row["start"]), {})
        if row["observed"] is None:
            row["observed"] = old.get("observed")
        if row["forecast"] is None and same_coordinates and not meeting.get("locationConflict"):
            row["forecast"] = old.get("forecast")
    return current, current != stored


def restore_archive_seed(output: Path, archive: Path) -> None:
    index = read_json(output / "index.json", {"version": 1, "seasons": []})
    for season in read_json(archive / "index.json", {})["seasons"]:
        verify_export(season, archive)
        season_file = Path(f"season/{season}.json")
        previous = read_json(output / season_file, {})
        data = read_json(archive / season_file, {})
        merge_snapshot(previous, data)
        previous_sessions = _sessions(previous)
        for identity, row in _sessions(data).items():
            saved = previous_sessions.get(identity, {})
            for field in ("replay", "replayFormat", "prediction", "radio"):
                if field in saved:
                    row[field] = saved[field]
        previous_meetings = {meeting["key"]: meeting for meeting in previous.get("meetings", [])}
        for meeting in data["meetings"]:
            key = meeting["key"]
            path = Path(f"weather/{season}/{key}.json")
            payload = read_json(archive / path, {})
            old_meeting = previous_meetings.get(key)
            if old_meeting is not None and meeting["circuitId"] == old_meeting["circuitId"]:
                old_weather = read_json(output / path, {"rows": []})
                recorded = {(row["key"], row["start"]): row for row in old_weather["rows"]}
                same_location = (meeting["lat"], meeting["lon"]) == (old_meeting["lat"], old_meeting["lon"])
                for row in payload["rows"]:
                    old = recorded.get((row["key"], row["start"]), {})
                    if row["observed"] is None:
                        row["observed"] = old.get("observed")
                    if row["forecast"] is None and same_location and not meeting.get("locationConflict"):
                        row["forecast"] = old.get("forecast")
            atomic_json(payload, output / path)
        for path in (Path(f"teammates/{season}.json"), Path(f"f1-5/{season}.json")):
            atomic_json(read_json(archive / path, {}), output / path)
        atomic_json(data, output / season_file)
        index["seasons"] = sorted({*index["seasons"], season}, reverse=True)
    atomic_json(index, output / "index.json")


def update_season(
    season: int, output: Path, *, radio: bool = False, retry: bool = False, refresh_calendar: bool = True,
    replay_seed: Path | None = None,
) -> bool:
    path = output / f"season/{season}.json"
    previous = read_json(path, {})
    activity_path = output / f"activity/{season}.json"
    activity = read_json(activity_path, {"jobs": {}, "activity": []})
    jobs = activity["jobs"].copy()
    client = OpenF1Client()
    try:
        if not refresh_calendar:
            load_season_catalog(season, manifest_dir=MANIFEST_DIR)
        try:
            outputs = _load_master_outputs(season, refresh_calendar, client)
        except (MasterDataError, OpenF1Error, OSError) as error:
            load_season_catalog(season, manifest_dir=MANIFEST_DIR)
            print(f"Calendar refresh for {season}: {error}. Using the saved calendar.", flush=True)
            outputs = _load_master_outputs(season, False, client)
        calendar = season_payload(season, manifest_dir=MANIFEST_DIR)
    except (*JOB_ERRORS, OpenF1Error, MasterDataError) as error:
        print(f"Calendar refresh for {season} is unavailable: {error}", flush=True)
        return False
    if not calendar["meetings"]:
        return False
    now = pd.Timestamp.now(tz="UTC")
    upcoming = []
    completed = []
    for meeting in calendar["meetings"]:
        if meeting["status"] in {"cancelled", "postponed"}:
            continue
        active = [row for row in meeting["sessions"] if row["status"] not in {"cancelled", "postponed"} and row["start"]]
        for row in active:
            start = pd.Timestamp(row["start"])
            if row["end"] and pd.Timestamp(row["end"]) <= now - pd.Timedelta(hours=1):
                completed.append((meeting, row))
            if now < start <= now + pd.Timedelta(hours=24):
                upcoming.append((meeting, row, active))

    def run(meeting: dict, purpose: str, key: int, **kwargs):
        return run_weekend_weather_pipeline(
            season=season, meeting_key=meeting["key"], purpose=purpose, target_session_key=key,
            decision_time=pd.Timestamp.now(tz="UTC").isoformat(),
            master_loader=lambda _season, _refresh: outputs,
            weekend_loader=lambda sessions, **options: ingest_weekend(
                sessions, client=client, include_radio=purpose == "team_radio", **options,
            ),
            **kwargs,
        )

    def attempt(kind: str, identity: str, label: str, operation) -> None:
        try:
            status = "available" if operation() else "unavailable"
        except (*JOB_ERRORS, WikidataError) as error:
            status = "unavailable"
            print(f"{kind} for {label}: {error}", flush=True)
        record_job(jobs, identity, label, status, now, reset=retry)

    for meeting, row, active in sorted(upcoming, key=lambda item: item[1]["start"]):
        key = row["key"]
        if not (output / f"forecast/{key}.json").is_file() and may_attempt(jobs, f"Forecast:{key}", now, reset=retry):
            attempt("Forecast", f"Forecast:{key}", f"{meeting['name']} · {row['name']}", lambda: capture_forecast(
                output, row, lambda purpose, key, **options: run(meeting, purpose, key, **options),
            ))
        training = pre_qualifying_training(row, active, pd.Timestamp.now(tz="UTC"))
        if training is None:
            continue
        existing = read_json(output / f"prediction/{key}.json", {})
        training_key = existing.get("trainingSession")
        previous_training = next((item for item in active if item["key"] == training_key), None)
        if previous_training and previous_training["end"] and previous_training["end"] >= training["end"] and has_prediction(output, row):
            continue
        identity = f"Qualifying prediction:{key}:{training['key']}"
        if may_attempt(jobs, identity, now, reset=retry):
            attempt("Qualifying prediction", identity, f"{meeting['name']} · {row['name']}", lambda: publish_prediction(
                output, row, training, lambda purpose, key, **options: run(meeting, purpose, key, **options),
            ))

    calendar_sessions = _sessions(calendar)
    seeded = replay_seed is not None and import_replay_seed(output, replay_seed, [row["key"] for _, row in completed])
    selected_core: list[int] = []

    def select_core(catalog: SeasonCatalog, cutoff: pd.Timestamp) -> dict[int, list[int]]:
        pending = pending_sessions(catalog, cutoff, previous, public_session_ids=calendar_sessions.keys())
        selected = {}
        for meeting_key, keys in reversed(list(pending.items())):
            due = [key for key in keys if may_attempt(jobs, f"Session results:{key}", now, reset=retry)]
            if due:
                due = due[-max(0, 12 - len(selected_core)):]
                selected[meeting_key] = due
                selected_core.extend(due)
            if len(selected_core) >= 12:
                break
        return selected

    imminent = any(
        session_kind(row) in {"qualifying", "sprint_qualifying"}
        and pd.Timestamp(row["start"]) <= now + pd.Timedelta(hours=1)
        for _, row, _ in upcoming
    )
    if not imminent:
        if refresh_calendar:
            reviewed, _ = load_reviewed_circuits()
            def resolve_reference(circuit_key: int) -> bool:
                reference, _ = load_circuit_reference(circuit_key)
                _enrich_circuit(outputs["circuit"], reference, manifest_path=outputs["manifest"])
                return True

            for meeting, circuit_key in missing_circuit_references(calendar, previous, reviewed.keys()):
                identity = f"Circuit reference:{meeting['circuitId']}"
                attempt("Circuit reference", identity, meeting["name"], lambda: resolve_reference(circuit_key))
        backfill(season, select_core, client=client, outputs=outputs)
    replay_due = [
        (meeting, row) for meeting, row in reversed(completed)
        if not (output / f"re-live/{row['key']}.html").is_file()
        and may_attempt(jobs, f"Replay:{row['key']}", now, reset=retry)
    ]
    if not imminent:
        radio_due = [
            (meeting, row) for meeting, row in reversed(completed)
            if jobs.get(f"Team radio:{row['key']}", {}).get("status") != "available"
            and may_attempt(jobs, f"Team radio:{row['key']}", now, reset=retry)
        ] if radio else []

        def export_radio(meeting: dict, key: int) -> bool:
            run(meeting, "team_radio", key, with_forecast=False)
            return publish_radio(output, key)

        def export_replay(meeting: dict, row: dict) -> bool:
            run(meeting, "replay", row["key"], with_forecast=False)
            return publish_replay(output, season, meeting, row, radio=radio)

        for meeting, row in radio_due[:3]:
            attempt("Team radio", f"Team radio:{row['key']}", f"{meeting['name']} · {row['name']}", lambda: export_radio(meeting, row["key"]))
        for meeting, row in replay_due[:3]:
            attempt("Replay", f"Replay:{row['key']}", f"{meeting['name']} · {row['name']}", lambda: export_replay(meeting, row))
    data = season_payload(season, manifest_dir=MANIFEST_DIR)
    if not data["meetings"]:
        print(f"No calendar for {season} is ready for publication.", flush=True)
        return False
    data = json.loads(json.dumps(data))
    merge_snapshot(previous, data)
    catalog = load_season_catalog(season, manifest_dir=MANIFEST_DIR)
    now = pd.Timestamp.now(tz="UTC")
    sessions = _sessions(data)
    eligible = _eligible_sessions(catalog, now, sessions.keys())
    scoring = eligible.loc[eligible["session_name"].str.casefold().isin(("race", "sprint"))]
    meeting_names = {row["key"]: meeting["name"] for meeting in data["meetings"] for row in meeting["sessions"]}
    loaded = {row["key"]: row for row in sessions.values()}
    for key in selected_core:
        session = calendar_sessions[f"openf1:session:{key}"]
        row = loaded.get(key, {})
        status = row.get("dataStatus", "unavailable") if row.get("results") else "partial" if row.get("roster") else "unavailable"
        record_job(jobs, f"Session results:{key}", f"{meeting_names.get(key, season)} · {session['name']}", status, now, reset=retry)
    for session in sessions.values():
        session["canLoad"] = False
        key = session["key"]
        session["replay"] = all((output / file).is_file() for file in (
            f"re-live/{key}.html", f"re-live/{key}.json.gz", f"replay/{key}.json.gz",
        ))
        if session["replay"]:
            session["replayFormat"] = "gzip"
        session["prediction"] = has_prediction(output, session)
        session["radio"] = radio and any(
            clip["audio"] or clip.get("sourceUrl")
            for clip in read_json(output / f"radio/{key}.json", {"clips": []})["clips"]
        )
    missing = [source_session_key(key) for key in scoring["session_id"] if not scoring_result_available(sessions.get(key, {}))]
    data["archive"] = {
        "scoringAvailable": len(scoring) - len(missing), "scoringTotal": len(scoring), "missingScoring": missing, "live": True,
    }
    reference = PROJECT_ROOT / "config" / f"season_archive_{season}.json"
    if reference.is_file() and not missing:
        expected = read_json(reference, {})
        if f"openf1:session:{expected['final_session']}" in set(scoring["session_id"]):
            try:
                data["archive"] = validate_archive(data, scoring_calendar(catalog.sessions), expected)
            except DashboardDataError as error:
                print(f"Season archive verification: {error}", flush=True)
                if previous.get("archive", {}).get("errors") == []:
                    data = keep_verified_archive(previous, data)
    old_meetings = {meeting["key"]: meeting for meeting in previous.get("meetings", [])}
    weather = {
        meeting["key"]: _merge_weather(output, season, meeting, old_meetings.get(meeting["key"], {}))
        for meeting in data["meetings"]
    }
    if jobs != activity["jobs"]:
        recent = sorted(jobs.values(), key=lambda row: row["time"], reverse=True)[:300]
        atomic_json({**activity, "jobs": jobs, "activity": recent}, activity_path)
    changed = not previous or data | {"asOf": previous["asOf"]} != previous or any(changed for _, changed in weather.values())
    if changed:
        write_extras(output, data, MANIFEST_DIR, weather={key: payload for key, (payload, _) in weather.items()})
        atomic_json(data, path)
    coverage = f"{season}: {data['archive']['scoringAvailable']}/{len(scoring)} due scoring sessions available."
    print(coverage, flush=True)
    if summary := os.getenv("GITHUB_STEP_SUMMARY"):
        with Path(summary).open("a", encoding="utf-8") as stream:
            stream.write(f"\n{coverage}\n\n")
            for identity, row in jobs.items():
                if activity["jobs"].get(identity) != row:
                    stream.write(f"- {row['kind']} · {row['name']} · {row['status']}\n")
    return changed or seeded or jobs != activity["jobs"]


def next_pipeline_wake(output: Path, now: pd.Timestamp, *, radio: bool) -> pd.Timestamp | None:
    switch = first_session_week(read_json(output / f"season/{now.year}.json", {}))
    due_times = [switch] if switch is not None and switch > now else []
    for season in (now.year, now.year - 1):
        snapshot = read_json(output / f"season/{season}.json", {})
        jobs = read_json(output / f"activity/{season}.json", {"jobs": {}})["jobs"]
        standings = [
            {row["session_id"] for row in snapshot.get(key, {}).get("history", [])}
            for key in ("driverStandings", "constructorStandings")
        ]
        completed_scoring = [
            row for row in _sessions(snapshot).values() if row["name"].casefold() in {"race", "sprint"}
            and row["status"] not in {"cancelled", "postponed"} and row["end"]
            and pd.Timestamp(row["end"]) <= now - pd.Timedelta(hours=1)
        ]
        latest = max(completed_scoring, key=lambda row: row["end"], default=None)
        for meeting in snapshot.get("meetings", []):
            if meeting["status"] in {"cancelled", "postponed"}:
                continue
            sessions = [
                row for row in meeting["sessions"] if row["status"] not in {"cancelled", "postponed"}
                and row["start"] and session_kind(row)
            ]
            imminent = [
                pd.Timestamp(row["start"]) for row in sessions if session_kind(row) in {"qualifying", "sprint_qualifying"}
                and now < pd.Timestamp(row["start"]) <= now + pd.Timedelta(hours=1)
            ]
            after_qualifying = max(imminent, default=now)
            for row in sessions:
                key = row["key"]
                start = pd.Timestamp(row["start"])
                forecast_open = max(now, start - pd.Timedelta(hours=24))
                if forecast_open < start and not (output / f"forecast/{key}.json").is_file():
                    when = next_attempt(jobs, f"Forecast:{key}", forecast_open)
                    if when is not None and when < start:
                        due_times.append(when)
                if forecast_open < start and session_kind(row) in {"qualifying", "sprint_qualifying"}:
                    prior = read_json(output / f"prediction/{key}.json", {})
                    published = next((item for item in sessions if item["key"] == prior.get("trainingSession")), None)
                    practices = sorted(
                        (item for item in sessions if session_kind(item) == "practice" and item["end"]),
                        key=lambda item: item["end"],
                    )
                    practice_windows = [(item, pd.Timestamp(item["end"]) + pd.Timedelta(minutes=30)) for item in practices]
                    for index, (practice, opens) in enumerate(practice_windows):
                        closes = min(start, practice_windows[index + 1][1]) if index + 1 < len(practice_windows) else start
                        opens = max(opens, forecast_open)
                        if opens >= closes or (published and published["end"] >= practice["end"] and has_prediction(output, row)):
                            continue
                        when = next_attempt(jobs, f"Qualifying prediction:{key}:{practice['key']}", opens)
                        if when is not None and when < closes:
                            due_times.append(when)
                if not row["end"]:
                    continue
                completed = max(after_qualifying, pd.Timestamp(row["end"]) + pd.Timedelta(hours=1))
                scoring = session_kind(row) in {"race", "sprint"}
                needs_core = (
                    not row["roster"] or not row["results"] or row["dataStatus"] == "unavailable"
                    or (scoring and not scoring_result_available(row))
                    or (latest is not None and latest["id"] == row["id"] and any(row["id"] not in known for known in standings))
                )
                missing_jobs = {
                    f"Session results:{key}": needs_core,
                    f"Replay:{key}": not row.get("replay"),
                    f"Team radio:{key}": radio and jobs.get(f"Team radio:{key}", {}).get("status") != "available",
                }
                for identity, missing in missing_jobs.items():
                    if missing and (when := next_attempt(jobs, identity, completed)) is not None:
                        due_times.append(when)
    return min(due_times, default=None)


def first_session_week(snapshot: dict) -> pd.Timestamp | None:
    starts = [
        pd.Timestamp(row["start"]) for meeting in snapshot.get("meetings", [])
        if meeting["status"] not in {"cancelled", "postponed"}
        for row in meeting["sessions"] if row["start"] and row["status"] not in {"cancelled", "postponed"}
    ]
    if not starts:
        return None
    first = min(starts).tz_convert("UTC").normalize()
    return first - pd.Timedelta(days=first.weekday())


def update_index(output: Path, now: pd.Timestamp, selected: int) -> bool:
    path = output / "index.json"
    previous = read_json(path, {"version": 1, "seasons": []})
    year = now.year
    seasons = sorted({*previous["seasons"], year, selected}, reverse=True)
    pending = [season for season in seasons if not (output / f"season/{season}.json").is_file()]
    first_week = first_session_week(read_json(output / f"season/{year}.json", {}))
    active = year
    if first_week is None or now < first_week:
        for season in seasons:
            if season >= year or season in pending:
                continue
            snapshot = read_json(output / f"season/{season}.json", {})
            if any(row.get("results") or row.get("roster") or row.get("replay") for row in _sessions(snapshot).values()):
                active = season
                break
    index = {"version": 1, "seasons": seasons, "activeSeason": active, "pendingSeasons": pending}
    if index == previous:
        return False
    atomic_json(index, path)
    return True


def verify_pages_export(output: Path) -> None:
    index = read_json(output / "index.json", {})
    pending = index["pendingSeasons"]
    if index["activeSeason"] not in index["seasons"]:
        raise DashboardDataError("The Pages export is missing its active season.")
    for season in index["seasons"]:
        if season in pending:
            continue
        data = read_json(output / f"season/{season}.json", {})
        if data.get("season") != season:
            raise DashboardDataError(f"The Pages export is missing season {season}.")
        for row in _sessions(data).values():
            key = row["key"]
            if row.get("prediction") and not has_prediction(output, row):
                raise DashboardDataError(f"Invalid pre-qualifying prediction for session {key}.")
            if row.get("replayFormat") == "gzip" and not all((output / file).is_file() for file in (
                f"re-live/{key}.html", f"re-live/{key}.json.gz", f"replay/{key}.json.gz",
            )):
                raise DashboardDataError(f"Incomplete replay export for session {key}.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Refresh the static season dashboard from completed sessions.")
    parser.add_argument("--season", type=int)
    parser.add_argument("--export", type=Path, required=True)
    parser.add_argument("--radio", action="store_true")
    parser.add_argument("--retry", action="store_true")
    parser.add_argument("--verify", action="store_true")
    parser.add_argument("--cached-calendar", action="store_true")
    parser.add_argument("--clock", type=Path)
    parser.add_argument("--archive-seed", type=Path)
    parser.add_argument("--replay-seed", type=Path)
    args = parser.parse_args()
    if args.verify:
        verify_pages_export(args.export)
        return
    now = pd.Timestamp.now(tz="UTC")
    active = now.year
    selected = args.season or active
    if args.archive_seed is not None:
        restore_archive_seed(args.export, args.archive_seed)
    removed = not args.radio and remove_radio_exports(args.export)
    changed = update_season(selected, args.export, radio=args.radio, retry=args.retry,
                            refresh_calendar=not args.cached_calendar, replay_seed=args.replay_seed)
    if args.season is None and (not changed or not args.cached_calendar) and (args.export / f"season/{active - 1}.json").is_file():
        changed = update_season(active - 1, args.export, radio=args.radio, refresh_calendar=not args.cached_calendar,
                                replay_seed=args.replay_seed) or changed
    changed = update_index(args.export, pd.Timestamp.now(tz="UTC"), selected) or changed or removed or args.archive_seed is not None
    if args.clock is not None:
        due = next_pipeline_wake(args.export, pd.Timestamp.now(tz="UTC"), radio=args.radio)
        atomic_json({"nextWake": int(due.timestamp()) if due is not None else None, "radio": args.radio}, args.clock)
    if path := os.getenv("GITHUB_OUTPUT"):
        with Path(path).open("a", encoding="utf-8") as file:
            file.write(f"changed={str(changed).lower()}\n")


if __name__ == "__main__":
    main()
