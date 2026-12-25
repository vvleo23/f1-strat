from __future__ import annotations

import base64
from pathlib import Path
from typing import Any

import pandas as pd

from f1_pipeline.settings import CURATED_DATA_DIR
from f1_pipeline.sources.team_radio import radio_audio_path, radio_manifests, read_radio_manifest


def _time(value: Any) -> pd.Timestamp | None:
    parsed = pd.to_datetime(value, utc=True, errors="coerce")
    return parsed if isinstance(parsed, pd.Timestamp) and pd.notna(parsed) else None


def radio_release_time(record: dict) -> pd.Timestamp | None:
    if (
        record.get("status") != "available"
        or record.get("availability_basis") != "observed_audio_retrieval"
    ):
        return None
    observed = _time(record.get("available_at"))
    event = _time(record.get("event_time"))
    return max(observed, event) if observed is not None and event is not None else None


def has_radio_audio(session_key: int, cutoff: pd.Timestamp) -> bool:
    for path in radio_manifests(CURATED_DATA_DIR, session_key):
        record = read_radio_manifest(path)
        released = radio_release_time(record)
        if (
            record.get("session_key") == session_key
            and isinstance(record.get("clip_id"), str) and isinstance(record.get("driver_number"), int)
            and released is not None and released <= cutoff
            and radio_audio_path(path, record) is not None
        ):
            return True
    return False


def _transcript(path: Path, clip: dict, cut: pd.Timestamp, *, archive: bool) -> dict:
    candidates = []
    for candidate in path.parent.glob(f"{path.stem}.*.transcript.json"):
        record = read_radio_manifest(candidate)
        generated = _time(record.get("generated_at"))
        if (
            record.get("status") == "available"
            and record.get("clip_id") == clip["clip_id"]
            and record.get("audio_sha256") == clip.get("audio_sha256")
            and isinstance(record.get("text"), str)
            and generated is not None
            and generated <= cut
        ):
            candidates.append((generated, record["text"]))
    if not candidates:
        return {}
    generated, text = (max if archive else min)(candidates)
    return {"text": text, "available_at": generated.isoformat()}


def _clips(session_key: int, roster: pd.DataFrame) -> list[tuple[Path, dict]]:
    identities = {
        int(row.driver_number): (row.name_acronym, row.team_name)
        for row in roster.reindex(columns=["driver_number", "name_acronym", "team_name"])
        .dropna(subset=["driver_number"]).itertuples()
    }
    clips = []
    for path in radio_manifests(CURATED_DATA_DIR, session_key):
        record = read_radio_manifest(path)
        driver = record.get("driver_number")
        event = _time(record.get("event_time"))
        if (
            record.get("session_key") != session_key
            or not isinstance(record.get("clip_id"), str)
            or not isinstance(driver, int)
            or event is None
        ):
            continue
        name, team = identities.get(driver, (None, None))
        record.update(
            name=str(name) if pd.notna(name) and name else f"#{driver}",
            team=str(team) if pd.notna(team) and team else None,
            event_time=event.isoformat(),
        )
        clips.append((path, record))
    return sorted(clips, key=lambda clip: (clip[1]["event_time"], clip[1]["clip_id"]))


def replay_radio(session_key: int, roster: pd.DataFrame, cut: pd.Timestamp) -> list[dict]:
    records = []
    for path, clip in _clips(session_key, roster):
        released = radio_release_time(clip)
        if released is None or released > cut:
            continue
        audio = radio_audio_path(path, clip)
        if audio is None:
            continue
        try:
            encoded = base64.b64encode(audio.read_bytes()).decode("ascii")
        except OSError:
            continue
        records.append({
            "clip_id": clip["clip_id"],
            "driver_number": clip["driver_number"],
            "name": clip["name"],
            "team": clip["team"],
            "event_time": clip["event_time"],
            "available_at": released.isoformat(),
            "audio": encoded,
            "transcript": _transcript(path, clip, cut, archive=False),
        })
    return records


def render_radio_archive(session_key: int, roster: pd.DataFrame, focus_driver: int | None) -> None:
    import streamlit as st

    st.title("Post-session radio")
    now = pd.Timestamp.now(tz="UTC")
    clips = [
        (path, clip)
        for path, clip in _clips(session_key, roster)
        if (checked := _time(clip.get("checked_at"))) is not None and checked <= now
    ]
    if not clips:
        st.info("No OpenF1 team radio clips are stored for this session.")
        return
    options = ["All drivers", "Driver and team", "Driver only"] if focus_driver is not None else ["All drivers"]
    scope = st.selectbox("Radio filter", options, index=int(focus_driver is not None))
    focus_team = next(
        (row.team_name for row in roster.reindex(columns=["driver_number", "team_name"]).itertuples()
         if pd.notna(row.driver_number) and int(row.driver_number) == focus_driver and pd.notna(row.team_name)),
        None,
    )
    clips = [
        (path, clip) for path, clip in clips
        if scope == "All drivers" or clip["driver_number"] == focus_driver
        or (scope == "Driver and team" and focus_team is not None and clip["team"] == focus_team)
    ]
    if not clips:
        st.info("No archived clips match this filter.")
        return
    labels = [
        f"{clip['name']} · {_time(clip['event_time']).strftime('%H:%M:%S UTC')}"
        for _, clip in clips
    ]
    selected = st.selectbox("Clip", range(len(clips)), format_func=labels.__getitem__)
    path, clip = clips[selected]
    audio = radio_audio_path(path, clip)
    try:
        audio_data = audio.read_bytes() if audio is not None else None
    except OSError:
        audio_data = None
    if audio_data is None:
        st.info("Audio is unavailable for this clip.")
    else:
        st.audio(audio_data, format="audio/mpeg")
    transcript = _transcript(path, clip, now, archive=True)
    if transcript:
        st.caption("Automatic transcript")
        st.text(transcript["text"])
    else:
        st.caption("No transcript available.")
