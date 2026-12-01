from __future__ import annotations

import argparse
import hashlib
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd

from f1_pipeline.persistence import atomic_json, file_lock, sha256
from f1_pipeline.settings import CURATED_DATA_DIR
from f1_pipeline.sources.team_radio import radio_audio_path, radio_manifests, read_radio_manifest


def main() -> None:
    parser = argparse.ArgumentParser(description="Transcribe archived team radio clips locally.")
    parser.add_argument("--session-key", type=int, required=True)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--whisper-cli", default="whisper-cli")
    parser.add_argument("--ffmpeg", default="ffmpeg")
    args = parser.parse_args()
    if not args.model.is_file():
        parser.error("The configured whisper.cpp model does not exist.")
    model_sha = sha256(args.model)
    counts = {"available": 0, "unavailable": 0}
    for path in radio_manifests(CURATED_DATA_DIR, args.session_key):
        clip = read_radio_manifest(path)
        audio = radio_audio_path(path, clip)
        if audio is None:
            continue
        audio_sha = clip["audio_sha256"]
        identity = hashlib.sha256(f"{audio_sha}|{model_sha}".encode()).hexdigest()[:16]
        output = path.with_name(f"{path.stem}.{identity}.transcript.json")
        with file_lock(output):
            previous = read_radio_manifest(output)
            if previous.get("status") == "available":
                counts["available"] += 1
                continue
            result = {
                "clip_id": clip["clip_id"],
                "audio_sha256": audio_sha,
                "model": args.model.name,
                "model_sha256": model_sha,
            }
            try:
                with TemporaryDirectory() as temporary:
                    wav = Path(temporary) / "clip.wav"
                    prefix = wav.with_suffix("")
                    subprocess.run(
                        [args.ffmpeg, "-nostdin", "-loglevel", "error", "-i", str(audio),
                         "-ar", "16000", "-ac", "1", "-c:a", "pcm_s16le", str(wav)],
                        check=True, timeout=30, capture_output=True,
                    )
                    subprocess.run(
                        [args.whisper_cli, "-m", str(args.model), "-f", str(wav),
                         "-l", "auto", "-otxt", "-of", str(prefix)],
                        check=True, timeout=180, capture_output=True,
                    )
                    text = prefix.with_suffix(".txt").read_text(encoding="utf-8").strip()
                if not text:
                    raise ValueError("No speech was transcribed.")
                result.update(status="available", text=text)
            except (OSError, ValueError, subprocess.SubprocessError) as exc:
                result.update(status="unavailable", error=str(exc))
            result["generated_at"] = pd.Timestamp.now(tz="UTC").isoformat()
            atomic_json(result, output)
            counts[result["status"]] += 1
    print(f"Transcripts available: {counts['available']}. Failed: {counts['unavailable']}.")


if __name__ == "__main__":
    main()
