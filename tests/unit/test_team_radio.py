import unittest
from pathlib import Path

import pandas as pd

from f1_pipeline.dashboard.team_radio import radio_release_time
from f1_pipeline.session_facts import normalize_session_fact


class TeamRadioTest(unittest.TestCase):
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
