from __future__ import annotations

import gzip
import json
from pathlib import Path
from tempfile import NamedTemporaryFile

import pandas as pd

from f1_pipeline.analysis.qualifying_prediction import QualifyingPredictionError, build_qualifying_prediction
from f1_pipeline.dashboard.read_models import DashboardDataError, MANIFEST_DIR, load_forecast
from f1_pipeline.dashboard.replay_details import forecast_records, replay_weather_forecasts
from f1_pipeline.dashboard.web_extras import prediction_payload, radio_archive, radio_audio
from f1_pipeline.dashboard.web_re_live import re_live_payload, replay_document
from f1_pipeline.dashboard.web_replay import replay_payload
from f1_pipeline.persistence import atomic_json, atomic_parquet, sha256
from f1_pipeline.planning import SessionPlanningError
from f1_pipeline.replay.circle_of_doom import CircleOfDoomError
from f1_pipeline.sources.open_meteo import load_forecast as fetch_forecast
from f1_pipeline.sources.weekend_weather_pipeline import WeekendWeatherPipelineError


JOB_ERRORS = (
    DashboardDataError, QualifyingPredictionError, SessionPlanningError,
    CircleOfDoomError, WeekendWeatherPipelineError, OSError, ValueError,
)


def read_json(path: Path, default: dict) -> dict:
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else default


def next_attempt(jobs: dict, job: str, earliest: pd.Timestamp, *, reset: bool = False) -> pd.Timestamp | None:
    previous = jobs.get(job)
    if not previous or reset:
        return earliest
    if previous["attempts"] >= 3:
        return None
    waits = (15, 15) if job.startswith("Qualifying prediction:") else (60, 300)
    retry = pd.Timestamp(previous["time"]) + pd.Timedelta(minutes=waits[previous["attempts"] - 1])
    return max(earliest, retry)


def may_attempt(jobs: dict, job: str, now: pd.Timestamp, *, reset: bool = False) -> bool:
    due = next_attempt(jobs, job, now, reset=reset)
    return due is not None and due <= now


def record_job(jobs: dict, job: str, name: str, status: str, now: pd.Timestamp, *, reset: bool = False) -> None:
    attempts = 0 if reset else jobs.get(job, {}).get("attempts", 0)
    jobs[job] = {"kind": job.split(":")[0], "name": name, "status": status, "time": now.isoformat(), "attempts": attempts + 1}
    print(f"{job} {name}: {status}", flush=True)


def write_bytes(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as temporary:
        pending = Path(temporary.name)
    try:
        pending.write_bytes(content)
        pending.replace(path)
    finally:
        pending.unlink(missing_ok=True)


def observed_forecast(*args, **kwargs):
    kwargs["refresh"] = True
    frame, result = fetch_forecast(*args, **kwargs)
    frame["retrieved_at"] = pd.Timestamp.now(tz="UTC")
    frame["available_at"] = frame["retrieved_at"]
    frame["availability_basis"] = "observed_capture"
    return frame, result


def capture_forecast(output: Path, session: dict, run) -> bool:
    key = session["key"]
    manifest, _ = run("forecast", key, forecast_loader=observed_forecast)
    if manifest["jobs"].get("open_meteo", {}).get("status") != "available":
        return False
    start = pd.Timestamp(session["start"])
    frame = load_forecast(key, manifest_dir=MANIFEST_DIR)
    if frame.empty:
        return False
    start_window = start - pd.Timedelta(hours=2)
    end_window = pd.Timestamp(session["end"]) + pd.Timedelta(hours=2) if session["end"] else start + pd.Timedelta(hours=4)
    rows = forecast_records(frame.loc[frame["valid_time"].between(start_window, end_window)], start)
    if not rows:
        return False
    atomic_json({"rows": rows}, output / f"forecast/{key}.json")
    return True


def publish_prediction(output: Path, session: dict, training: dict, run) -> bool:
    key = session["key"]
    start = pd.Timestamp(session["start"])
    manifest, manifest_path = run("qualifying_prediction", key, with_forecast=False)
    now = pd.Timestamp.now(tz="UTC")
    if now >= start:
        return False
    evidence = manifest["jobs"].get("openf1_weekend_facts", {}).get("sessions", [])
    usable = [row for row in evidence if row.get("endpoints", {}).get("laps", {}).get("status") in {"available", "stale"}]
    evidence_keys = {row["session_key"] for row in usable}
    if training["key"] not in evidence_keys and (output / f"prediction/{key}.json").is_file():
        return False
    used = [row for row in manifest["context"]["sessions"] if row["source_session_key"] in evidence_keys] if usable else []
    if not used:
        return False
    evidence_key = max(used, key=lambda row: row["scheduled_end_utc"])["source_session_key"]
    manifest["selection"]["decision_time"] = now.isoformat()
    calculation_input = manifest_path.with_name(f"pages_qualifying_input_{key}_{now.value}.json")
    forecast = read_json(output / f"forecast/{key}.json", {"rows": []})["rows"]
    if forecast:
        forecast_path = calculation_input.with_suffix(".parquet")
        atomic_parquet(pd.DataFrame(forecast).rename(columns={"temperature": "temperature_2m"}), forecast_path)
        manifest["jobs"]["open_meteo"] = {
            "status": "available", "curated_path": str(forecast_path), "curated_sha256": sha256(forecast_path),
        }
    atomic_json(manifest, calculation_input)
    snapshot, _ = build_qualifying_prediction(manifest, calculation_input, trigger_type="scheduled_pre_session")
    payload = prediction_payload(key, include_actual=False)
    if (
        pd.Timestamp.now(tz="UTC") >= start or payload.get("decisionTime") != now.isoformat()
        or not any(row["predicted_position"] is not None for row in payload["rows"])
    ):
        return False
    payload["trainingSession"] = evidence_key
    payload["calculation"] = {field: snapshot[field] for field in (
        "calculation_id", "trigger_type", "input_manifest_sha256", "feature_version", "calculation_version", "status",
    )}
    atomic_json(payload, output / f"prediction/{key}/{snapshot['calculation_id']}.json")
    atomic_json(payload, output / f"prediction/{key}.json")
    return True


def publish_radio(output: Path, key: int) -> bool:
    archive = radio_archive(key, include_source=True)
    for clip in archive["clips"]:
        if not clip["audio"]:
            continue
        data = radio_audio(key, clip["key"])
        clip["audio"] = data is not None
        if data is not None:
            write_bytes(output / f"radio/{key}/{clip['key']}.mp3", data)
    if not archive["clips"]:
        return False
    previous = {clip["key"]: clip for clip in read_json(output / f"radio/{key}.json", {"clips": []})["clips"]}
    for clip in archive["clips"]:
        old = previous.get(clip["key"])
        if old is not None:
            clip["audio"] = clip["audio"] or (old["audio"] and (output / f"radio/{key}/{clip['key']}.mp3").is_file())
            clip["transcript"] = clip["transcript"] or old["transcript"]
            clip["sourceUrl"] = clip["sourceUrl"] or old.get("sourceUrl")
        previous[clip["key"]] = clip
    archive["clips"] = sorted(previous.values(), key=lambda clip: (clip["time"], clip["key"]))
    atomic_json(archive, output / f"radio/{key}.json")
    return any(clip["audio"] or clip.get("sourceUrl") for clip in archive["clips"])


def remove_radio_exports(output: Path) -> bool:
    root = output.resolve()
    radio_dir = root / "radio"
    if not radio_dir.is_dir() or radio_dir.resolve() != radio_dir:
        return False
    files = [file for file in radio_dir.rglob("*") if file.is_file() and file.resolve().is_relative_to(radio_dir)]
    if not files:
        return False
    for file in files:
        file.unlink()
    for file in (root / "season").glob("*.json"):
        season = read_json(file, {})
        flagged = [row for meeting in season["meetings"] for row in meeting["sessions"] if row.get("radio")]
        if not flagged:
            continue
        for row in flagged:
            row["radio"] = False
            replay_file = root / f"re-live/{row['key']}.json.gz"
            if replay_file.is_file():
                payload = json.loads(gzip.decompress(replay_file.read_bytes()))
                if payload.get("team_radio"):
                    payload["team_radio"] = []
                    write_bytes(replay_file, gzip.compress(json.dumps(payload, separators=(",", ":")).encode(), mtime=0))
        atomic_json(season, file)
        activity_path = root / f"activity/{season['season']}.json"
        activity = read_json(activity_path, {})
        for row in flagged:
            activity.get("jobs", {}).pop(f"Team radio:{row['key']}", None)
        if activity:
            atomic_json(activity, activity_path)
    return True


def publish_replay(
    output: Path, season: int, meeting: dict, session: dict, *, radio: bool, local_forecasts: bool = False,
) -> bool:
    key = session["key"]
    racing = session["name"].casefold() in {"race", "sprint"}
    recorded = replay_payload(key, manifest_dir=MANIFEST_DIR, include_forecast=False, require_positions=racing)
    relive = re_live_payload(season, meeting["key"], key, None, public=True, include_radio=radio)
    if not recorded["frames"] or not relive["frames"]:
        return False
    relive["session_key"] = key
    rows = read_json(output / f"forecast/{key}.json", {"rows": []})["rows"]
    cutoff = pd.Timestamp(relive["race_end"])
    if local_forecasts:
        try:
            forecast = load_forecast(key, manifest_dir=MANIFEST_DIR)
        except DashboardDataError:
            forecast = pd.DataFrame()
        verified, historical = replay_weather_forecasts(forecast, pd.Timestamp(relive["race_start"]), cutoff)
        rows.extend(verified)
        if historical:
            relive["historical_forecasts"] = historical
    relive["forecasts"] = [row for row in rows if pd.Timestamp(row["available_at"]) <= cutoff]
    recorded["events"]["forecast"] = [
        {"release": row["available_at"], "valid_time": row["valid_time"], "temperature_2m": row["temperature"],
         "precipitation": row["precipitation"]}
        for row in rows if pd.Timestamp(row["available_at"]) <= pd.Timestamp(recorded["end"])
    ]
    for mode, payload in (("replay", recorded), ("re-live", relive)):
        content = json.dumps(payload, allow_nan=False, separators=(",", ":")).encode()
        write_bytes(output / f"{mode}/{key}.json.gz", gzip.compress(content, mtime=0))
    write_bytes(output / f"re-live/{key}.html", replay_document(static_session=key, compressed=True).encode())
    return True


def import_replay_seed(output: Path, seed: Path, keys: list[int]) -> bool:
    changed = False
    for key in keys:
        paths = (Path(f"re-live/{key}.json.gz"), Path(f"replay/{key}.json.gz"))
        document = output / f"re-live/{key}.html"
        if not all((seed / path).is_file() for path in paths):
            continue
        encoded = [(seed / path).read_bytes() for path in paths]
        relive, recorded = (json.loads(gzip.decompress(payload)) for payload in encoded)
        if (
            not relive.get("frames") or relive.get("session_key") != key
            or not recorded.get("frames") or recorded.get("session") != key
            or relive.get("team_radio") or relive.get("strategy_recommendations") or relive.get("strategy_evaluations")
        ):
            raise DashboardDataError(f"Invalid public replay import for session {key}.")
        if document.is_file() and all((output / path).is_file() for path in paths):
            historical = relive.get("historical_forecasts")
            if not historical:
                continue
            path = output / paths[0]
            published = json.loads(gzip.decompress(path.read_bytes()))
            if published.get("historical_forecasts"):
                continue
            published["historical_forecasts"] = historical
            content = json.dumps(published, allow_nan=False, separators=(",", ":")).encode()
            write_bytes(path, gzip.compress(content, mtime=0))
        else:
            for path, payload in zip(paths, encoded):
                write_bytes(output / path, payload)
            write_bytes(document, replay_document(static_session=key, compressed=True).encode())
        changed = True
    return changed


def refresh_replay_documents(output: Path) -> None:
    for path in (output / "re-live").glob("*.html"):
        if not path.stem.isascii() or not path.stem.isdecimal():
            continue
        compressed = path.with_suffix(".json.gz").is_file()
        if compressed or path.with_suffix(".json").is_file():
            write_bytes(path, replay_document(static_session=int(path.stem), compressed=compressed).encode())
