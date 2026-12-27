from __future__ import annotations

import argparse
from pathlib import Path

from f1_pipeline.dashboard.read_models import MANIFEST_DIR
from f1_pipeline.dashboard.season_media import JOB_ERRORS, publish_replay
from f1_pipeline.dashboard.web_data import season_payload


def main() -> None:
    parser = argparse.ArgumentParser(description="Export local recordings for the public dashboard.")
    parser.add_argument("--season", required=True, type=int)
    parser.add_argument("--session", required=True, type=int, nargs="+")
    parser.add_argument("--output", type=Path, default=Path("cache/pages-local-replays"))
    args = parser.parse_args()
    season = season_payload(args.season, manifest_dir=MANIFEST_DIR)
    sessions = {
        session["key"]: (meeting, session)
        for meeting in season["meetings"] for session in meeting["sessions"]
        if session["status"] == "completed"
    }
    failed = []
    for key in dict.fromkeys(args.session):
        if key not in sessions:
            failed.append(key)
            continue
        meeting, session = sessions[key]
        try:
            if publish_replay(args.output, args.season, meeting, session, radio=False, local_forecasts=True):
                print(f"Exported {key} {meeting['name']} · {session['name']}", flush=True)
                continue
        except JOB_ERRORS as error:
            print(f"Session {key}: {error}", flush=True)
        failed.append(key)
    if failed:
        parser.exit(1, f"No replay was exported for sessions {', '.join(map(str, failed))}.\n")


if __name__ == "__main__":
    main()
