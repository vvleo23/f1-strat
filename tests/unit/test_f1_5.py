from __future__ import annotations

import unittest

import pandas as pd

from f1_pipeline.analysis.f1_5 import championship_standings, score_results


class F15ResultsTest(unittest.TestCase):
    def test_exclusions_promote_drivers_and_points_restart_per_session(self) -> None:
        race = pd.DataFrame({
            "session_id": "r1",
            "session_kind": "race",
            "driver_number": [1, 2, 3, 4, 5, 6, 7, 8],
            "team_name": ["McLaren", "Audi", "Racing Bulls", "Audi", "Audi", "Audi", "Audi", "Audi"],
            "position": pd.array([1, 2, 3, 4, None, 5, 6, 7], dtype="Int64"),
            "dnf": [False, False, False, False, True, False, False, True],
            "dns": [False, False, False, False, False, True, False, False],
            "dsq": [False, False, False, False, False, False, True, False],
        })
        sprint = race.iloc[:4].assign(session_id="s1", session_kind="sprint")
        results = score_results(pd.concat([race, sprint], ignore_index=True), {"McLaren"}, {2})

        race_results = results.loc[results["session_id"].eq("r1")].set_index("driver_number")
        sprint_results = results.loc[results["session_id"].eq("s1")].set_index("driver_number")
        self.assertEqual(race_results["f1_5_position"].dropna().to_dict(), {3: 1, 4: 2, 8: 3})
        self.assertEqual(race_results["f1_5_points"].to_dict(), {3: 25, 4: 18, 5: 0, 6: 0, 7: 0, 8: 15})
        self.assertEqual(race_results.loc[[5, 6, 7, 8], "result_status"].tolist(), ["DNF", "DNS", "DSQ", "DNF"])
        self.assertEqual(sprint_results["f1_5_points"].to_dict(), {3: 8, 4: 7})

    def test_team_changes_apply_to_each_session_and_to_constructor_points(self) -> None:
        results = pd.DataFrame({
            "session_id": ["r1", "r2", "r3"],
            "session_kind": "race",
            "driver_number": 3,
            "team_name": ["Red Bull Racing", "Racing Bulls", "Audi"],
            "position": 1,
            "dnf": False,
            "dns": False,
            "dsq": False,
        })
        scored = score_results(results, {"Red Bull Racing"}, set())
        drivers = championship_standings(scored, "driver_number")
        teams = championship_standings(scored, "team_name")

        self.assertEqual(scored["session_id"].tolist(), ["r2", "r3"])
        self.assertEqual(drivers.set_index("driver_number")["f1_5_points"].to_dict(), {3: 50})
        self.assertEqual(teams.set_index("team_name")["f1_5_points"].to_dict(), {"Audi": 25, "Racing Bulls": 25})
        self.assertEqual(teams["rank"].tolist(), [1, 1])

    def test_grand_prix_countback_breaks_equal_points_and_keeps_shared_ranks(self) -> None:
        scored = pd.DataFrame({
            "driver_number": [4, 4, 3, 3, 7, 8],
            "session_kind": ["race", "sprint", "race", "sprint", "sprint", "sprint"],
            "f1_5_position": pd.array([1, 8, 2, 1, 10, 9], dtype="Int64"),
            "f1_5_points": [25, 1, 18, 8, 0, 0],
        })

        standings = championship_standings(scored, "driver_number")
        self.assertEqual(standings["driver_number"].tolist(), [4, 3, 7, 8])
        self.assertEqual(standings["rank"].tolist(), [1, 2, 3, 3])
