from __future__ import annotations

import argparse
import gzip
import json
import os
import re
from functools import partial
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pandas as pd

from f1_pipeline.dashboard.job_client import JobServiceError, get_job, submit_job
from f1_pipeline.dashboard.read_models import (
    DashboardDataError, DEMO_MANIFEST_DIR, PROJECT_ROOT, load_season_catalog,
    source_meeting_key, source_session_key,
)
from f1_pipeline.dashboard.web_data import index_payload, season_payload, session_table
from f1_pipeline.dashboard.web_demo import clear_showcase, export_showcase
from f1_pipeline.dashboard.replay_service import replay_decision_time
from f1_pipeline.dashboard.web_replay import replay_payload
from f1_pipeline.dashboard.web_re_live import re_live_payload, replay_document
from f1_pipeline.dashboard.web_extras import (
    activity_payload, f15_payload, prediction_payload, radio_archive, radio_audio, teammate_metrics, weekend_weather,
)
from f1_pipeline.persistence import atomic_json
from f1_pipeline.replay.circle_of_doom import CircleOfDoomError

WEB_ROOT = PROJECT_ROOT / "web"
JOB_URL = os.getenv("F1_JOB_SERVICE_URL", "http://127.0.0.1:8765")


def export_site(output: Path, *, include_replay: bool, fetch_showcase: bool = False) -> None:
    if include_replay:
        export_showcase(output, fetch=fetch_showcase)
        return
    index = index_payload(DEMO_MANIFEST_DIR)
    if not index["seasons"]:
        raise DashboardDataError("No demo season is available to export.")
    clear_showcase(output)
    for season in index["seasons"]:
        data = season_payload(season, manifest_dir=DEMO_MANIFEST_DIR)
        atomic_json(data, output / f"season/{season}.json")
    atomic_json(index, output / "index.json")


def job_intent(season: int, meeting_key: int, session_key: int | None, action: str, focus: int | None = None) -> dict:
    catalog = load_season_catalog(season)
    meetings = catalog.meetings.loc[catalog.meetings["meeting_id"].map(source_meeting_key).eq(meeting_key)]
    if meetings.empty:
        raise ValueError("This weekend is unavailable.")
    meeting = meetings.iloc[0]
    if pd.notna(meeting["superseded_by_meeting_id"]) or meeting["status"] in {"cancelled", "postponed"}:
        raise ValueError("This weekend is unavailable.")
    now = pd.Timestamp.now(tz="UTC")
    sessions = catalog.sessions.loc[catalog.sessions["meeting_id"].eq(meeting["meeting_id"])]
    ends = pd.to_datetime(sessions["scheduled_end_utc"], utc=True, errors="coerce")
    eligible = [
        {"key": source_session_key(row.session_id), "name": row.session_name, "end": row.scheduled_end_utc, "status": row.status}
        for row in sessions.loc[
            ends.le(now) & sessions["superseded_by_session_id"].isna()
            & ~sessions["is_cancelled"] & ~sessions["status"].isin(("cancelled", "postponed"))
        ].sort_values("scheduled_start_utc").itertuples()
    ]
    if action == "weekend":
        if not eligible:
            raise ValueError("No sessions can be downloaded yet.")
        target = next((row for row in eligible if row["name"].casefold() == "race"), eligible[-1])
        end = pd.to_datetime(meeting["planned_end_utc"], utc=True, errors="coerce")
        cutoff = min(end, now) if pd.notna(end) else pd.Timestamp(target["end"])
        session_keys = []
        purpose = "weekend_complete_v1"
        refresh = any(row["status"] != "completed" for row in eligible)
    elif action == "qualifying_prediction":
        matching = sessions.loc[
            sessions["session_id"].eq(f"openf1:session:{session_key}")
            & sessions["session_name"].str.contains("qualifying|shootout", case=False)
            & sessions["superseded_by_session_id"].isna() & ~sessions["is_cancelled"]
        ]
        if matching.empty:
            raise ValueError("Select a qualifying session.")
        row = matching.iloc[0]
        start = pd.to_datetime(row["scheduled_start_utc"], utc=True, errors="coerce")
        if pd.isna(start):
            raise ValueError("The qualifying start time is unavailable.")
        return {
            "season": season, "meeting_key": meeting_key, "target_session_key": session_key,
            "purpose": action, "decision_time": min(now, start).isoformat(),
        }
    else:
        target = next((row for row in eligible if row["key"] == session_key), None)
        if target is None or action not in {"core", "reload", "replay", "team_radio", "race_strategy"}:
            raise ValueError("This action is unavailable for the selected session.")
        purpose = "weekend" if action in {"core", "reload"} else action
        refresh = action in {"reload", "team_radio"} or target["status"] != "completed"
        cutoff = min(now, replay_decision_time(target["end"], session_table(target["key"], "laps", None)))
        session_keys = [target["key"]]
        if purpose == "weekend" and target["name"].casefold() == "race":
            session_keys += [row["key"] for row in eligible if row["name"].casefold() == "qualifying"]
    result = {
        "season": season, "meeting_key": meeting_key, "target_session_key": target["key"],
        "purpose": purpose, "decision_time": cutoff.isoformat(),
        "refresh": refresh, "session_keys": session_keys,
    }
    if action == "race_strategy":
        if target["name"].casefold() != "race" or focus is None:
            raise ValueError("Select a driver in a Grand Prix race.")
        result.update(focus_driver=focus, session_keys=[])
    return result


class DashboardHandler(SimpleHTTPRequestHandler):
    def setup(self) -> None:
        self.request.settimeout(15)
        super().setup()

    def list_directory(self, path: str):
        self.send_error(HTTPStatus.NOT_FOUND)
        return None

    def send_data(self, data: bytes, content_type: str, status: HTTPStatus = HTTPStatus.OK) -> None:
        compressed = "gzip" in self.headers.get("Accept-Encoding", "") and len(data) > 1024
        if compressed:
            data = gzip.compress(data, compresslevel=3)
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Vary", "Accept-Encoding")
        if compressed:
            self.send_header("Content-Encoding", "gzip")
        self.end_headers()
        self.wfile.write(data)

    def reply(self, body: dict, status: HTTPStatus = HTTPStatus.OK) -> None:
        self.send_data(json.dumps(body, separators=(",", ":"), allow_nan=False).encode(), "application/json", status)

    def do_GET(self) -> None:
        url = urlsplit(self.path)
        if not url.path.startswith("/api/"):
            super().do_GET()
            return
        try:
            match url.path.split("/"):
                case ["", "api", "index"]:
                    self.reply(index_payload())
                case ["", "api", "season", season] if re.fullmatch(r"[0-9]{4}", season):
                    self.reply(season_payload(int(season)))
                case ["", "api", "re-live"]:
                    self.send_data(replay_document().encode(), "text/html; charset=utf-8")
                case ["", "api", "re-live-data"]:
                    params = parse_qs(url.query)
                    self.reply(re_live_payload(
                        int(params.get("season", ["0"])[0]), int(params.get("meeting", ["0"])[0]),
                        int(params.get("session", ["0"])[0]), int(params["focus"][0]) if "focus" in params else None,
                    ))
                case ["", "api", "prediction", key] if re.fullmatch(r"[0-9]{1,10}", key):
                    self.reply(prediction_payload(int(key)))
                case ["", "api", "weather", season, meeting] if season.isdecimal() and meeting.isdecimal():
                    self.reply(weekend_weather(int(season), int(meeting)))
                case ["", "api", "radio", key] if re.fullmatch(r"[0-9]{1,10}", key):
                    self.reply(radio_archive(int(key)))
                case ["", "api", "radio", key, clip] if key.isdecimal() and re.fullmatch(r"[a-f0-9]{64}", clip):
                    audio = radio_audio(int(key), clip)
                    if audio is None:
                        self.reply({"error": "Audio unavailable."}, HTTPStatus.NOT_FOUND)
                    else:
                        self.send_data(audio, "audio/mpeg")
                case ["", "api", "f1-5", season] if season.isdecimal():
                    params = parse_qs(url.query, keep_blank_values=True)
                    self.reply(f15_payload(
                        int(season), params.get("team") if "custom" in params else None,
                        [int(number) for number in params.get("driver", [])],
                    ))
                case ["", "api", "activity", season] if season.isdecimal():
                    self.reply(activity_payload(int(season)))
                case ["", "api", "teammates", season] if season.isdecimal():
                    params = parse_qs(url.query)
                    self.reply(teammate_metrics(
                        int(season), int(params.get("first", ["0"])[0]), int(params.get("second", ["0"])[0]),
                        params.get("team", [""])[0],
                        params.get("kind", ["all"])[0], params.get("format", ["combined"])[0],
                    ))
                case ["", "api", "replay", key] if re.fullmatch(r"[0-9]{1,10}", key):
                    raw_cut = parse_qs(url.query).get("decision_time", [None])[0]
                    cut = pd.to_datetime(raw_cut, utc=True) if raw_cut else None
                    if cut is not None and pd.isna(cut):
                        raise ValueError("Invalid decision time.")
                    self.reply(replay_payload(int(key), decision_time=cut))
                case ["", "api", "jobs", job_id] if re.fullmatch(r"[0-9a-f]{20}", job_id):
                    self.reply(get_job(JOB_URL, job_id))
                case _:
                    self.reply({"error": "Not found."}, HTTPStatus.NOT_FOUND)
        except (DashboardDataError, CircleOfDoomError, ValueError, OSError) as error:
            self.reply({"error": str(error)}, HTTPStatus.UNPROCESSABLE_ENTITY)
        except JobServiceError as error:
            self.reply({"error": str(error)}, HTTPStatus.SERVICE_UNAVAILABLE)

    def do_POST(self) -> None:
        if self.path != "/api/jobs":
            self.reply({"error": "Not found."}, HTTPStatus.NOT_FOUND)
            return
        origin = self.headers.get("Origin")
        host = self.headers.get("Host", "")
        if origin and origin != f"http://{host}":
            self.reply({"error": "Please use the local dashboard to submit jobs."}, HTTPStatus.FORBIDDEN)
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 4096 or self.headers.get_content_type() != "application/json":
                raise ValueError("Invalid request.")
            body = json.loads(self.rfile.read(size))
            focus = int(body["focus"]) if body.get("focus") is not None else None
            payload = job_intent(int(body["season"]), int(body["meeting"]), body.get("session"), body["action"], focus)
            self.reply(submit_job(JOB_URL, payload), HTTPStatus.ACCEPTED)
        except (DashboardDataError, KeyError, TypeError, ValueError) as error:
            self.reply({"error": str(error)}, HTTPStatus.BAD_REQUEST)
        except JobServiceError as error:
            self.reply({"error": str(error)}, HTTPStatus.SERVICE_UNAVAILABLE)


def main() -> None:
    parser = argparse.ArgumentParser(description="Serve the local dashboard or export a public demo.")
    parser.add_argument("--port", type=int, default=8502)
    parser.add_argument("--export", type=Path)
    parser.add_argument("--include-replay", action="store_true")
    parser.add_argument("--fetch-showcase", action="store_true")
    args = parser.parse_args()
    if args.export:
        export_site(args.export, include_replay=args.include_replay, fetch_showcase=args.fetch_showcase)
        return
    directory = WEB_ROOT / "dist"
    if not (directory / "index.html").is_file():
        parser.error("Build the dashboard first with npm --prefix web run build.")
    handler = partial(DashboardHandler, directory=directory)
    with ThreadingHTTPServer(("127.0.0.1", args.port), handler) as server:
        print(f"Dashboard at http://127.0.0.1:{args.port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
