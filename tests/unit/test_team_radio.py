import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import pandas as pd

from f1_pipeline.dashboard.season_media import publish_radio
from f1_pipeline.dashboard.team_radio import has_radio_audio, radio_release_time
from f1_pipeline.persistence import sha256
from f1_pipeline.session_facts import normalize_session_fact
from f1_pipeline.sources.team_radio import radio_recording_url


class TeamRadioTest(unittest.TestCase):
    def test_public_export_preserves_original_recording_when_archiving_fails(self) -> None:
        source = "https://livetiming.formula1.com/static/event/TeamRadio/radio.mp3"
        self.assertEqual(radio_recording_url(source), source)
        self.assertIsNone(radio_recording_url(source.replace("livetiming.formula1.com", "example.test")))
        archive = {"clips": [{"key": "clip", "time": "2026-07-26T14:00:00Z", "audio": True,
                              "transcript": None, "sourceUrl": source}]}
        with TemporaryDirectory() as work, patch(
            "f1_pipeline.dashboard.season_media.radio_archive", return_value=archive,
        ), patch("f1_pipeline.dashboard.season_media.radio_audio", return_value=None):
            output = Path(work)
            self.assertTrue(publish_radio(output, 1))
            clip = json.loads((output / "radio/1.json").read_bytes())["clips"][0]
            self.assertFalse(clip["audio"])
            self.assertEqual(clip["sourceUrl"], source)

    def test_silver_clip_keeps_the_event_time_and_observed_metadata_time(self) -> None:
        event = pd.Timestamp("2026-07-26T14:00:00Z")
        retrieval = pd.Timestamp("2026-07-26T16:00:00Z")
        source = pd.DataFrame([{
            "driver_number": 87, "date": event,
            "recording_url": "https://livetiming.formula1.com/static/event/TeamRadio/radio.mp3",
        }])
        fact_name, facts = normalize_session_fact(
            "team_radio", source, session_key=1, retrieved_at=retrieval,
            ingested_at=retrieval, raw_path=Path("test.parquet"), raw_sha256="hash",
        )

        self.assertEqual(fact_name, "team_radio_clip")
        self.assertEqual(facts.iloc[0]["event_time"], event)
        self.assertEqual(facts.iloc[0]["available_at"], retrieval)
        self.assertEqual(facts.iloc[0]["availability_basis"], "observed_retrieval")

    def test_replay_release_requires_observed_audio_and_passage_of_event_time(self) -> None:
        clip = {
            "status": "available",
            "event_time": "2026-07-26T14:00:00Z",
            "available_at": "2026-07-26T16:00:00Z",
            "availability_basis": "observed_audio_retrieval",
        }

        self.assertEqual(radio_release_time(clip), pd.Timestamp("2026-07-26T16:00:00Z"))
        self.assertEqual(
            radio_release_time({**clip, "available_at": "2026-07-26T13:59:00Z"}),
            pd.Timestamp("2026-07-26T14:00:00Z"),
        )
        self.assertIsNone(radio_release_time({**clip, "status": "unavailable"}))
        self.assertIsNone(radio_release_time({**clip, "availability_basis": "simulated_event_time"}))

    def test_radio_badge_requires_released_audio_for_the_selected_session(self) -> None:
        with TemporaryDirectory() as work, patch("f1_pipeline.dashboard.team_radio.CURATED_DATA_DIR", Path(work)):
            directory = Path(work) / "team_radio/session_1"
            directory.mkdir(parents=True)
            audio = directory / "recording.mp3"
            audio.write_bytes(b"recorded audio")
            digest = sha256(audio)
            verified_file = audio.rename(directory / f"recording.clip.{digest}.mp3")
            (directory / "recording.clip.json").write_text(json.dumps({
                "status": "available", "session_key": 1, "driver_number": 87, "clip_id": "recording",
                "event_time": "2026-07-26T14:00:00Z", "available_at": "2026-07-26T16:00:00Z",
                "availability_basis": "observed_audio_retrieval", "audio_sha256": digest,
            }), encoding="utf-8")
            cutoff = pd.Timestamp("2026-07-26T16:00:00Z")
            self.assertTrue(has_radio_audio(1, cutoff))
            self.assertFalse(has_radio_audio(2, cutoff))
            self.assertFalse(has_radio_audio(1, pd.Timestamp("2026-07-26T15:00:00Z")))
            verified_file.write_bytes(b"partial write")
            self.assertFalse(has_radio_audio(1, cutoff))
