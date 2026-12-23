from __future__ import annotations

import json
import tempfile
from pathlib import Path

import pandas as pd

from f1_pipeline.analysis.qualifying_prediction import build_qualifying_prediction
from f1_pipeline.dashboard.read_models import DashboardDataError, MANIFEST_DIR, load_season_catalog, select_session_manifest
from f1_pipeline.dashboard.replay_service import REPLAY_REQUIRED_ENDPOINTS
from f1_pipeline.dashboard.web_data import season_payload
from f1_pipeline.dashboard.web_extras import prediction_payload
from f1_pipeline.dashboard.web_re_live import re_live_payload, replay_document
from f1_pipeline.dashboard.web_replay import replay_payload
from f1_pipeline.persistence import atomic_json
from f1_pipeline.planning import plan_sessions_for_purpose
from f1_pipeline.settings import ARTIFACTS_DIR
from f1_pipeline.sources.weekend_weather_pipeline import (
    _load_master_outputs, _selected_meeting_context, run_weekend_weather_pipeline,
)

SEASON = 2026
MEETING = 1308
RACE = 11731
QUALIFYING = 11730


def clear_showcase(output: Path) -> None:
    for name in (f"replay/{RACE}.json", f"re-live/{RACE}.json", f"re-live/{RACE}.html", f"prediction/{QUALIFYING}.json", "replay/11342.json"):
        (output / name).unlink(missing_ok=True)


def _calculation_input(context: dict, purpose: str, target: int, cutoff: pd.Timestamp, path: Path) -> dict:
    plan = plan_sessions_for_purpose(
        context["sessions"], purpose=purpose, decision_time=cutoff, target_session_key=target,
    )
    sessions = []
    for row in plan["selected_sessions"]:
        key = row["source_session_key"]
        required = REPLAY_REQUIRED_ENDPOINTS if key == RACE else ("drivers", "laps")
        try:
            manifest, _ = select_session_manifest(key, required, manifest_dir=MANIFEST_DIR)
        except DashboardDataError:
            if key == RACE:
                raise
            continue
        sessions.append(manifest)
    if not sessions:
        raise DashboardDataError(f"No recorded inputs are available for the demo {purpose}.")
    payload = {
        "selection": {"season": SEASON, "meeting_key": MEETING, "purpose": purpose, "decision_time": cutoff.isoformat()},
        "context": {**context, "sessions": plan["selected_sessions"], "target_session": plan["target_session"]},
        "jobs": {"openf1_weekend_facts": {"sessions": sessions}},
    }
    atomic_json(payload, path)
    return payload


def export_showcase(output: Path, *, fetch: bool) -> None:
    if fetch:
        run_weekend_weather_pipeline(
            season=SEASON, meeting_key=MEETING, target_session_key=RACE, purpose="weekend_complete_v1",
            decision_time=pd.Timestamp.now(tz="UTC").isoformat(), with_forecast=False,
        )
    try:
        load_season_catalog(SEASON, manifest_dir=MANIFEST_DIR)
    except DashboardDataError as error:
        raise DashboardDataError("The Sepang showcase needs local season data. Use --fetch-showcase to download it.") from error
    replay = replay_payload(RACE, manifest_dir=MANIFEST_DIR, include_forecast=False)
    context = _selected_meeting_context(_load_master_outputs(SEASON, False), MEETING)
    timestamps = {row["source_session_key"]: row for row in context["sessions"]}
    qualifying_start = pd.Timestamp(timestamps[QUALIFYING]["scheduled_start_utc"])
    data = season_payload(SEASON, manifest_dir=MANIFEST_DIR, public_replay=RACE)
    data["meetings"] = [meeting for meeting in data["meetings"] if meeting["key"] == MEETING]
    if not data["meetings"] or not any(session["replay"] for session in data["meetings"][0]["sessions"]):
        raise DashboardDataError("The Sepang race is unavailable for the Pages showcase.")
    for key in ("driverStandings", "constructorStandings"):
        rows = [row for row in data[key]["history"] if row["session_id"] == f"openf1:session:{RACE}"]
        data[key] = {"rows": rows, "history": rows}
    for key in ("ranges", "rangeMissing", "constructorRanges", "constructorRangeMissing"):
        data[key] = []
    data.update(demo=True, showcase={"race": RACE, "qualifying": QUALIFYING})

    with tempfile.TemporaryDirectory(prefix="pages-showcase-", dir=ARTIFACTS_DIR) as directory:
        work = Path(directory)
        input_path = work / "qualifying-input.json"
        inputs = _calculation_input(context, "qualifying_prediction", QUALIFYING, qualifying_start, input_path)
        build_qualifying_prediction(inputs, input_path, artifact_dir=work, manifest_dir=work)
        prediction = prediction_payload(QUALIFYING, calculation_dir=work)

        relive = re_live_payload(SEASON, MEETING, RACE, None, public=True, include_radio=False)

    decision_time = pd.to_datetime(prediction.get("decisionTime"), utc=True, errors="coerce")
    if pd.isna(decision_time) or decision_time > qualifying_start or not any(
        row["actual_position"] is not None and row["predicted_position"] is not None for row in prediction["rows"]
    ):
        raise DashboardDataError("No pre-qualifying prediction with an actual result is available for the demo.")
    if not relive["frames"]:
        raise DashboardDataError("No Re-Live frames are available for the demo.")
    for payload, name in (
        (replay, f"replay/{RACE}.json"), (relive, f"re-live/{RACE}.json"),
        (prediction, f"prediction/{QUALIFYING}.json"), (data, f"season/{SEASON}.json"),
    ):
        json.dumps(payload, allow_nan=False)
        atomic_json(payload, output / name)
    (output / f"re-live/{RACE}.html").write_text(replay_document(static_session=RACE), encoding="utf-8")
    atomic_json({"version": 1, "seasons": [SEASON]}, output / "index.json")
