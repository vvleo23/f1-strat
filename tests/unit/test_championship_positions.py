from __future__ import annotations

import unittest

import pandas as pd

from f1_pipeline.analysis.championship_positions import (
    position_ranges,
    remaining_points,
    scoring_calendar,
)


class ChampionshipPositionsTest(unittest.TestCase):
    def test_driver_and_constructor_points_limits(self) -> None:
        self.assertEqual(remaining_points("drivers", 1, 0), 25)
        self.assertEqual(remaining_points("drivers", 0, 1), 8)
        self.assertEqual(remaining_points("constructors", 1, 0), 43)
        self.assertEqual(remaining_points("constructors", 0, 1), 15)

    def test_equal_points_leave_open_both_rank_bounds(self) -> None:
        standings = pd.DataFrame({
            "position_current": [1, 2, 3, 4], "points_current": [101, 100, 75, 74]
        })

        ranges = position_ranges(standings, 25)

        self.assertEqual(ranges["best_position"].tolist(), [1, 1, 2, 3])
        self.assertEqual(ranges["worst_position"].tolist(), [2, 3, 4, 4])

    def test_final_snapshot_uses_official_ranks_even_when_points_are_tied(self) -> None:
        standings = pd.DataFrame({
            "position_current": [2, 1], "points_current": [100, 100]
        })

        ranges = position_ranges(standings, 0)

        self.assertEqual(ranges["best_position"].tolist(), [1, 2])
        self.assertEqual(ranges["worst_position"].tolist(), [1, 2])

    def test_calendar_retains_only_the_replacement_and_requires_all_announced_slots(self) -> None:
        calendar = pd.DataFrame([
            (f"race-{number}", number, "Race", "scheduled", False, None)
            for number in range(24)
        ] + [
            (f"sprint-{number}", number, "Sprint", "scheduled", False, None)
            for number in range(6)
        ] + [
            ("race-original", 24, "Race", "postponed", True, "race-1"),
        ], columns=[
            "session_id", "meeting_id", "session_name", "status", "is_cancelled",
            "superseded_by_session_id",
        ]).assign(scheduled_end_utc="2026-03-08T06:00:00Z")
        calendar.loc[0, ["status", "is_cancelled"]] = ["cancelled", True]

        scoring = scoring_calendar(calendar)

        self.assertIsNotNone(scoring)
        self.assertEqual(scoring["session_kind"].value_counts().to_dict(), {"race": 23, "sprint": 6})
        self.assertIn("race-1", set(scoring["session_id"]))
        self.assertNotIn("race-original", set(scoring["session_id"]))
        self.assertNotIn("race-0", set(scoring["session_id"]))
        self.assertIsNone(scoring_calendar(calendar.loc[calendar["session_id"].ne("sprint-5")]))
