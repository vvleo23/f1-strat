from __future__ import annotations

import unittest

from f1_pipeline.dashboard.pit_loss import PitLossConfigError, load_pit_loss


class PitLossConfigTest(unittest.TestCase):
    def test_hungary_uses_average_value_from_source_asset(self) -> None:
        result = load_pit_loss("Hungarian Grand Prix", "Hungary", "Hungaroring")

        self.assertIsNotNone(result)
        self.assertAlmostEqual(result.seconds, 21.6355)
        self.assertAlmostEqual(result.vsc_seconds, 12.9813)
        self.assertAlmostEqual(result.sc_seconds, 10.81775)
        self.assertEqual(result.source_asset, "docs/assets/pitstop.png")

    def test_unknown_circuit_has_no_global_fallback(self) -> None:
        result = load_pit_loss("Las Vegas Grand Prix", "Las Vegas Strip Circuit")

        self.assertIsNone(result)

    def test_sepang_has_its_own_historical_assumption(self) -> None:
        result = load_pit_loss("Sepang International Circuit", "Malaysia")

        self.assertIsNotNone(result)
        self.assertEqual(result.key, "sepang")
        self.assertEqual(result.seconds, 22.5)
        self.assertIn("malaysia", result.source_asset)

    def test_ambiguous_identifiers_fail_closed(self) -> None:
        with self.assertRaises(PitLossConfigError):
            load_pit_loss("Hungarian Grand Prix", "Belgian Grand Prix")


if __name__ == "__main__":
    unittest.main()
