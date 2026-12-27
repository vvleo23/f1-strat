import gzip
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd

from f1_pipeline.dashboard.replay_details import replay_weather_forecasts
from f1_pipeline.dashboard.season_media import import_replay_seed, refresh_replay_documents
from f1_pipeline.dashboard.web_replay import align, visible_events


class WebReplayTest(unittest.TestCase):
    def test_archived_weather_is_separate_from_verified_forecasts(self):
        start = pd.Timestamp("2026-07-26T14:00:00Z")
        cutoff = pd.Timestamp("2026-07-26T15:00:00Z")
        frame = pd.DataFrame([
            {"snapshot_id": "estimated", "available_at": start, "availability_basis": "conservative_documented_latency"},
            {"snapshot_id": "released", "available_at": start, "availability_basis": "observed_capture"},
            {"snapshot_id": "late", "available_at": pd.Timestamp("2026-07-26T15:01:00Z"), "availability_basis": "observed_capture"},
        ]).assign(valid_time=cutoff)

        verified, historical = replay_weather_forecasts(frame, start, cutoff)

        self.assertEqual([row["snapshot_id"] for row in verified], ["released"])
        self.assertEqual([row["snapshot_id"] for row in historical], ["estimated"])

    def test_seed_adds_replay_and_can_enrich_an_existing_player(self):
        with TemporaryDirectory() as work:
            seed, output = Path(work) / "seed", Path(work) / "output"
            for mode in ("re-live", "replay"):
                (seed / mode).mkdir(parents=True)
            relive = {"session_key": 1, "frames": [{}]}
            recorded = {"session": 1, "frames": [{}]}
            relive_path = Path("re-live/1.json.gz")
            (seed / relive_path).write_bytes(gzip.compress(json.dumps(relive).encode()))
            (seed / "replay/1.json.gz").write_bytes(gzip.compress(json.dumps(recorded).encode()))

            self.assertTrue(import_replay_seed(output, seed, [1]))
            self.assertFalse(import_replay_seed(output, seed, [1]))
            self.assertTrue((output / "re-live/1.html").is_file())
            published = {**relive, "team_radio": ["saved audio"], "forecasts": [{"temperature": 20}]}
            (output / relive_path).write_bytes(gzip.compress(json.dumps(published).encode()))
            archived = [{"temperature": 26}]
            (seed / relive_path).write_bytes(gzip.compress(json.dumps({**relive, "historical_forecasts": archived}).encode()))

            self.assertTrue(import_replay_seed(output, seed, [1]))
            result = json.loads(gzip.decompress((output / relive_path).read_bytes()))
            self.assertEqual(result, {**published, "historical_forecasts": archived})
            self.assertEqual((output / "replay/1.json.gz").read_bytes(), (seed / "replay/1.json.gz").read_bytes())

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
