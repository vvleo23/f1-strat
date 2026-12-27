import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

import pandas as pd

from f1_pipeline.dashboard.read_models import DashboardDataError
from f1_pipeline.dashboard.season_archive import validate_archive
from f1_pipeline.dashboard.season_update import (
    keep_verified_archive, merge_snapshot, missing_circuit_references, next_pipeline_wake, pending_sessions,
    pre_qualifying_training, restore_archive_seed, update_index,
)
from f1_pipeline.dashboard.season_media import read_json
from f1_pipeline.persistence import atomic_json
from f1_pipeline.dashboard.web_extras import teammate_metrics
from f1_pipeline.sources.openf1_weekend import plan_weekend_sessions
from f1_pipeline.sources.wikidata import load_reviewed_circuits, meeting_host, reviewed_host_matches


class SeasonArchiveTests(unittest.TestCase):
    def test_rollover_keeps_previous_results_until_the_first_session_week(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            atomic_json({"version": 1, "seasons": [2026]}, root / "index.json")
            race = {"id": "race", "results": [{"position": 1}]}
            atomic_json({"season": 2026, "meetings": [{"sessions": [race]}]}, root / "season/2026.json")
            january = pd.Timestamp("2027-01-01T00:00:00Z")
            self.assertTrue(update_index(root, january, 2027))
            self.assertEqual(read_json(root / "index.json", {}), {
                "version": 1, "seasons": [2027, 2026], "activeSeason": 2026, "pendingSeasons": [2027],
            })
            sessions = [
                {"start": "2027-02-26T14:00:00Z", "status": "cancelled"},
                {"start": "2027-03-05T14:00:00Z", "status": "planned"},
            ]
            atomic_json({"season": 2027, "meetings": [{"status": "planned", "sessions": sessions}]}, root / "season/2027.json")
            self.assertTrue(update_index(root, pd.Timestamp("2027-02-28T23:59:59Z"), 2027))
            self.assertEqual(read_json(root / "index.json", {})["activeSeason"], 2026)
            self.assertTrue(update_index(root, pd.Timestamp("2027-03-01T00:00:00Z"), 2027))
            self.assertEqual(read_json(root / "index.json", {})["activeSeason"], 2027)

    def test_next_job_waits_until_the_first_session_week(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            practice = {"id": "practice", "key": 12, "name": "Practice 1", "type": "Practice", "status": "planned",
                        "start": "2036-03-07T03:00:00Z", "end": "2036-03-07T04:00:00Z", "results": [],
                        "roster": {}, "dataStatus": "unavailable"}
            atomic_json({"season": 2036, "meetings": [{"status": "planned", "sessions": [practice]}]}, root / "season/2036.json")
            self.assertEqual(next_pipeline_wake(root, pd.Timestamp("2036-01-01T00:00:00Z"), radio=False),
                             pd.Timestamp("2036-03-03T00:00:00Z"))
            self.assertEqual(next_pipeline_wake(root, pd.Timestamp("2036-03-03T00:00:00Z"), radio=False),
                             pd.Timestamp("2036-03-06T03:00:00Z"))

    def test_sprint_prediction_window_needs_available_practice_and_closes_at_start(self):
        target = {"name": "Sprint Qualifying", "type": "Qualifying", "start": "2027-04-04T15:00:00Z"}
        first = {"name": "Practice 1", "type": "Practice", "end": "2027-04-04T13:00:00Z", "status": "completed"}
        cancelled = {"name": "Practice 2", "type": "Practice", "end": "2027-04-04T14:00:00Z", "status": "cancelled"}
        sessions = [first, cancelled]
        self.assertIsNone(pre_qualifying_training(target, sessions, pd.Timestamp("2027-04-04T13:29:00Z")))
        self.assertEqual(pre_qualifying_training(target, sessions, pd.Timestamp("2027-04-04T14:45:00Z")), first)
        self.assertIsNone(pre_qualifying_training(target, sessions, pd.Timestamp(target["start"])))

    def test_practice_replay_can_use_location_without_recorded_order(self):
        practice, = plan_weekend_sessions([{
            "source_session_key": 10, "session_type": "Practice", "session_name": "Practice 1",
        }], purpose="replay")
        self.assertIn("location", practice["required_endpoints"])
        self.assertIn("position", practice["optional_endpoints"])

    def test_calendar_refresh_selects_missing_reviewed_circuits_without_reloading_known_locations(self):
        def weekend(circuit: int, session: int, status: str = "completed", conflict: bool = False) -> dict:
            return {"circuitId": f"openf1:circuit:{circuit}", "lat": None, "lon": None,
                    "status": status, "locationConflict": conflict, "sessions": [
                        {"key": session, "name": "Race", "status": status},
                    ]}

        meetings = [weekend(9, 10), weekend(65, 20), {**weekend(149, 30, "cancelled"), "sessions": []},
                    weekend(150, 40, conflict=True), weekend(999, 50), weekend(9, 60)]
        previous = {"meetings": [{**weekend(65, 20), "lat": 19.4, "lon": -99.1}]}
        mapping, _ = load_reviewed_circuits()
        self.assertTrue({9, 65, 70, 149, 150, 152} <= mapping.keys())
        targets = missing_circuit_references({"meetings": meetings}, previous, mapping.keys())
        self.assertEqual([key for _, key in targets], [9, 149])

    def test_verified_archive_keeps_new_circuit_references_without_replacing_standings(self):
        meeting = {"key": 1, "circuitId": "openf1:circuit:9", "country": "United States",
                   "lat": None, "lon": None, "sessions": [{"id": "race", "results": [{"position": 1}]}]}
        second = {**meeting, "key": 2, "sessions": []}
        previous = {"meetings": [meeting, second], "driverStandings": {"rows": [{"position_current": 1}]}}
        fresh = {**meeting, "lat": 30.1328, "lon": -97.6411, "sessions": [{"id": "race", "results": [], "replay": True}]}
        refreshed = {"meetings": [fresh, {**fresh, "key": 2, "country": "Canada", "sessions": []}],
                     "driverStandings": {"rows": []}}

        result = keep_verified_archive(previous, refreshed)

        self.assertEqual(result["driverStandings"], previous["driverStandings"])
        self.assertEqual(result["meetings"][0]["lat"], 30.1328)
        self.assertEqual(result["meetings"][0]["lon"], -97.6411)
        self.assertIsNone(result["meetings"][1]["lat"])
        self.assertEqual(result["meetings"][0]["sessions"], [{"id": "race", "results": [{"position": 1}], "replay": True}])
        self.assertIsNone(previous["meetings"][0]["lat"])

    def test_scoring_results_and_final_snapshot_are_required(self):
        session_id = "openf1:session:10"
        calendar = pd.DataFrame([{
            "session_id": session_id, "session_kind": "race", "scheduled_end_utc": "2026-12-06T15:00:00Z",
        }])
        driver = {"driver_number": 12, "position": 1, "points": 25, "dns": False, "dsq": False}
        session = {"id": session_id, "results": [driver]}
        standing = {"position_current": 1, "points_current": 25, "session_id": session_id}
        data = {
            "meetings": [{"sessions": [session]}],
            "drivers": {12: {"name_acronym": "ANT"}},
            "driverStandings": {"rows": [{**standing, "driver_number": 12}]},
            "constructorStandings": {"rows": [{**standing, "team_name": "Mercedes"}]},
        }
        reference = {"race_count": 1, "final_session": 10, "drivers": [["ANT", 25]], "constructors": [["Mercedes", 25]]}
        self.assertEqual(validate_archive(data, calendar, reference)["scoringAvailable"], 1)
        session["results"] = []
        with self.assertRaisesRegex(DashboardDataError, "Missing or invalid scoring results: 10"):
            validate_archive(data, calendar, reference)

    def test_archive_uses_core_facts_and_omits_recordings(self):
        (plan,) = plan_weekend_sessions(
            [{"source_session_key": 10, "session_name": "Race", "session_type": "Race"}],
            purpose="season_archive",
        )
        self.assertTrue({"pit", "championship_drivers", "championship_teams"} <= set(plan["optional_endpoints"]))
        self.assertTrue({"location", "team_radio"} <= set(plan["skipped_endpoints"]))

    def test_reviewed_sepang_host_preserves_the_relocated_meeting(self):
        mappings, _ = load_reviewed_circuits()
        self.assertEqual(meeting_host(1308, 12), ("Malaysia", "MY"))
        self.assertTrue(reviewed_host_matches(mappings[12], "Malaysia"))
        self.assertFalse(reviewed_host_matches(mappings[12], "Bahrain"))
        self.assertIsNone(meeting_host(1308, 63))

    def test_comparison_respects_qualifying_and_sprint_scope(self):
        roster = {1: {"team_name": "Team"}, 2: {"team_name": "Team"}}
        result = [{"driver_number": 1, "position": 1}, {"driver_number": 2, "position": 2}]
        data = {"meetings": [{"circuit": "Track", "sessions": [
            {"id": str(i), "name": name, "results": result, "roster": roster, "condition": "Dry", "airTemperature": None}
            for i, name in enumerate(("Qualifying", "Sprint Qualifying", "Race"))
        ]}]}
        rows = teammate_metrics(2026, 1, 2, "Team", "qualifying", "sprint", data=data)["rows"]
        counts = {row["metric"]: row["first"]["Overall"] for row in rows}
        self.assertEqual(counts["Qualifying sessions"], "1")
        self.assertEqual(counts["Races"], "—")

    def test_scheduled_refresh_loads_only_due_sessions_with_gaps(self):
        sessions = pd.DataFrame([
            {
                "session_id": f"openf1:session:{number}", "meeting_id": "openf1:meeting:100",
                "session_name": name, "scheduled_end_utc": f"2027-04-04T{hour:02}:00:00Z",
                "superseded_by_session_id": None, "is_cancelled": False, "status": "completed",
            }
            for number, name, hour in ((1, "Practice 1", 10), (2, "Qualifying", 11), (3, "Race", 12), (11468, "Day 3", 9))
        ])
        previous = {"meetings": [{"sessions": [{
            "id": "openf1:session:1", "dataStatus": "available", "roster": {"12": {}},
        }]}]}
        catalog = SimpleNamespace(sessions=sessions)
        now = pd.Timestamp("2027-04-04T12:15:00Z")
        public_ids = {f"openf1:session:{number}" for number in (1, 2, 3)}
        self.assertEqual(pending_sessions(catalog, now, previous, public_session_ids=public_ids), {100: [1, 2]})

    def test_refresh_preserves_complete_results_and_standings_on_partial_fetch(self):
        race_id = "openf1:session:10"
        race = {
            "id": race_id, "name": "Race", "start": "2027-04-04T10:00:00Z", "end": "2027-04-04T12:00:00Z",
            "status": "completed", "dataStatus": "available", "roster": {},
            "results": [{"driver_number": 12, "position": 1, "points": 25, "dns": False, "dsq": False},
                        {"driver_number": 1, "position": 2, "points": 18, "dns": False, "dsq": False}],
        }
        rows = [
            {"session_id": race_id, "driver_number": 12, "position_current": 1, "points_current": 25},
            {"session_id": race_id, "driver_number": 1, "position_current": 2, "points_current": 18},
        ]
        meeting = {"key": 100, "circuitId": "circuit:1", "lat": 47.0, "lon": 19.0}
        previous = {
            "meetings": [{**meeting, "sessions": [race]}], "drivers": {}, "teams": {},
            "driverStandings": {"rows": rows, "history": rows},
            "constructorStandings": {"rows": [], "history": []},
        }
        current = {
            **previous, "meetings": [{**meeting, "lat": None, "lon": None, "sessions": [{
                **race, "results": race["results"][:1], "dataStatus": "partial",
            }]}],
            "driverStandings": {"rows": rows[:1], "history": rows[:1]},
        }
        merge_snapshot(previous, current)
        self.assertEqual(current["meetings"][0]["lat"], 47.0)
        self.assertEqual(current["meetings"][0]["sessions"][0]["results"], race["results"])
        self.assertEqual(current["driverStandings"]["rows"], rows)

    def test_new_archive_seeds_the_live_export_without_losing_media_or_other_seasons(self):
        with TemporaryDirectory() as directory:
            output, archive = Path(directory) / "live", Path(directory) / "new"
            race = {
                "id": "openf1:session:10", "name": "Race", "start": "2026-03-01T10:00:00Z",
                "end": "2026-03-01T12:00:00Z", "status": "completed", "dataStatus": "available",
                "roster": {}, "results": [], "replay": True, "replayFormat": "gzip",
            }
            meeting = {"key": 7, "circuitId": "circuit:1", "lat": 47.0, "lon": 19.0}
            standings = {"rows": [], "history": []}
            live = {"season": 2026, "meetings": [{**meeting, "sessions": [race]}], "drivers": {}, "teams": {},
                    "driverStandings": standings, "constructorStandings": standings}
            actual = {"driver_number": 12, "position": 1, "points": 25, "dns": False, "dsq": False}
            new = {**live, "meetings": [{**meeting, "sessions": [{**race, "results": [actual], "replay": False}]}],
                   "archive": {"scoringAvailable": 1, "scoringTotal": 1, "errors": []}}
            atomic_json({"version": 1, "seasons": [2026, 2025]}, output / "index.json")
            atomic_json(live, output / "season/2026.json")
            atomic_json({"season": 2025}, output / "season/2025.json")
            atomic_json({"version": 1, "seasons": [2026]}, archive / "index.json")
            atomic_json(new, archive / "season/2026.json")
            for path in ("weather/2026/7.json", "teammates/2026.json", "f1-5/2026.json"):
                atomic_json({"rows": []}, archive / path)

            restore_archive_seed(output, archive)

            merged = read_json(output / "season/2026.json", {})
            session = merged["meetings"][0]["sessions"][0]
            self.assertEqual(session["results"], [actual])
            self.assertTrue(session["replay"])
            self.assertEqual(read_json(output / "index.json", {})["seasons"], [2026, 2025])
            self.assertEqual(read_json(output / "season/2025.json", {}), {"season": 2025})
