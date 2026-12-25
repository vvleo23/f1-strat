import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd

from f1_pipeline.dashboard.season_media import refresh_replay_documents
from f1_pipeline.dashboard.web_replay import align, visible_events


class WebReplayTest(unittest.TestCase):
    def test_existing_players_refresh_without_rewriting_archived_payloads(self):
        with TemporaryDirectory() as work:
            output = Path(work)
            players = output / "re-live"
            players.mkdir()
            for key, suffix in ((1, ".json.gz"), (2, ".json")):
                (players / f"{key}.html").write_text("old player", encoding="utf-8")
                (players / f"{key}{suffix}").write_bytes(b"saved archive")
            (players / "3.html").write_text("no recording", encoding="utf-8")
            (players / "4.json").write_bytes(b"unpublished recording")

            refresh_replay_documents(output)

            for key, suffix in ((1, ".json.gz"), (2, ".json")):
                self.assertIn(f"'./{key}{suffix}'", (players / f"{key}.html").read_text(encoding="utf-8"))
                self.assertEqual((players / f"{key}{suffix}").read_bytes(), b"saved archive")
            self.assertEqual((players / "3.html").read_text(encoding="utf-8"), "no recording")
            self.assertFalse((players / "4.html").exists())

    def test_positions_use_previous_sample_and_respect_staleness(self):
        times = pd.to_datetime(["2026-07-26T14:00:02Z", "2026-07-26T14:00:30Z"])
        grid = pd.DataFrame({"time": times.as_unit("ns"), "driver_number": [1, 1]})
        source = pd.DataFrame({
            "date": ["2026-07-26T14:00:01Z", "2026-07-26T14:00:03Z"],
            "driver_number": [1, 1],
            "x": [100, 300],
        })
        result = align(grid, source, "date", ["x"], tolerance=pd.Timedelta(seconds=12))
        self.assertEqual(result["x"].iloc[0], 100)
        self.assertTrue(pd.isna(result["x"].iloc[1]))

    def test_events_require_both_timestamps_to_be_within_cutoff(self):
        facts = pd.DataFrame({
            "name": ["observed", "late", "future event", "unknown"],
            "event_time": ["2026-07-26T14:00:00Z"] * 2 + ["2026-07-26T14:03:00Z", None],
            "available_at": ["2026-07-26T14:01:00Z", "2026-07-26T14:02:00Z"] + ["2026-07-26T14:00:00Z"] * 2,
        })
        end = pd.Timestamp("2026-07-26T14:01:00Z")
        result = visible_events(facts, end)
        self.assertEqual(result["name"].tolist(), ["observed"])
        self.assertEqual(result.iloc[0]["release"], end)
