import unittest

import pandas as pd

from f1_pipeline.dashboard.web_replay import align, visible_events


class WebReplayTest(unittest.TestCase):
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
