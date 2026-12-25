from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import urlsplit

import pandas as pd
import requests

from f1_pipeline.persistence import atomic_json, file_lock, sha256

MAX_AUDIO_BYTES = 2 * 1024 * 1024


def radio_manifests(curated_dir: Path, session_key: int) -> list[Path]:
    return sorted((curated_dir / "team_radio" / f"session_{session_key}").glob("*.clip.json"))


def read_radio_manifest(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def radio_audio_path(manifest_path: Path, record: dict) -> Path | None:
    digest = record.get("audio_sha256")
    if not isinstance(digest, str) or len(digest) != 64:
        return None
    try:
        int(digest, 16)
        path = manifest_path.with_name(f"{manifest_path.stem}.{digest}.mp3")
        if path.stat().st_size <= MAX_AUDIO_BYTES and sha256(path) == digest:
            return path
    except (OSError, ValueError):
        pass
    return None


def radio_recording_url(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    try:
        source = urlsplit(value)
    except ValueError:
        return None
    if (
        source.scheme != "https"
        or source.netloc != "livetiming.formula1.com"
        or not source.path.startswith("/static/")
        or "/TeamRadio/" not in source.path
        or not source.path.lower().endswith(".mp3")
    ):
        return None
    return value


def _download_audio(url: str, manifest_path: Path) -> str:
    if not radio_recording_url(url):
        raise ValueError("Recording URL is outside the F1 Live Timing team radio archive.")
    temporary_path = None
    try:
        deadline = time.monotonic() + 15
        with requests.get(url, timeout=(5, 5), stream=True, allow_redirects=False) as response:
            if response.status_code != 200:
                raise ValueError(f"Audio download returned HTTP {response.status_code}.")
            with NamedTemporaryFile(dir=manifest_path.parent, delete=False) as temporary:
                temporary_path = Path(temporary.name)
                for chunk in response.iter_content(chunk_size=8192):
                    if time.monotonic() > deadline or temporary.tell() + len(chunk) > MAX_AUDIO_BYTES:
                        raise ValueError("Audio download exceeded its time or size limit.")
                    temporary.write(chunk)
        with temporary_path.open("rb") as stream:
            signature = stream.read(3)
        if len(signature) != 3 or (
            signature != b"ID3" and (signature[0] != 255 or signature[1] & 224 != 224)
        ):
            raise ValueError("The response did not contain recognizable MP3 audio.")
        digest = sha256(temporary_path)
        temporary_path.replace(manifest_path.with_name(f"{manifest_path.stem}.{digest}.mp3"))
        return digest
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)


def archive_team_radio(facts: pd.DataFrame, curated_dir: Path, session_key: int) -> int:
    failures = 0
    directory = curated_dir / "team_radio" / f"session_{session_key}"
    for row in facts.itertuples():
        identifier = hashlib.sha256(row.fact_id.encode("utf-8")).hexdigest()
        manifest_path = directory / f"{identifier}.clip.json"
        directory.mkdir(parents=True, exist_ok=True)
        with file_lock(manifest_path):
            previous = read_radio_manifest(manifest_path)
            if radio_audio_path(manifest_path, previous) is not None:
                continue
            record = {
                "clip_id": row.fact_id,
                "source": "openf1",
                "session_key": session_key,
                "driver_number": int(row.driver_number),
                "event_time": row.event_time.isoformat(),
                "metadata_retrieved_at": row.available_at.isoformat(),
                "recording_url": row.recording_url,
            }
            try:
                digest = _download_audio(row.recording_url, manifest_path)
            except (OSError, ValueError, requests.RequestException) as exc:
                failures += 1
                record.update(status="unavailable", error=str(exc))
            else:
                record.update(
                    status="available",
                    audio_sha256=digest,
                    available_at=pd.Timestamp.now(tz="UTC").isoformat(),
                    availability_basis="observed_audio_retrieval",
                )
            record["checked_at"] = pd.Timestamp.now(tz="UTC").isoformat()
            atomic_json(record, manifest_path)
    return failures
