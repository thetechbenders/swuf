# SPDX-License-Identifier: GPL-3.0-only
"""Deterministic checks for the inert McRib receiver sensitivity model."""

from fractions import Fraction
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from xml.etree import ElementTree

from scripts.mcrib_shadow.receiver import (
    CountVelocityEstimator,
    _snapshots,
    receiver_study,
    write_comparison_plot,
)


class ReceiverTest(unittest.TestCase):
    def test_ideal_motor_cancellation_and_delayed_servo_amplification(self):
        result = receiver_study()
        rows = {
            (r["model"], r["motor_order_hz"], r["variant"]): r
            for r in result["spectral_rows"]
        }
        ideal = rows["ideal_open_loop", 95, "combined"]
        delayed = rows["high_bandwidth_delayed", 95, "combined"]
        pure_shaper = rows["high_bandwidth_delayed", 95, "input_shaping"]
        self.assertEqual(ideal["motor_order_amplitude_um"], 0)
        self.assertEqual(ideal["motor_outcome"], "improvement")
        self.assertAlmostEqual(
            delayed["motor_ratio_to_matching_no_retiming"],
            1.862039337494467,
            places=12,
        )
        self.assertEqual(delayed["motor_outcome"], "amplification")
        self.assertLess(delayed["global_rms_ratio_to_nominal"], 1)
        self.assertTrue(delayed["global_rms_improved_with_motor_amplification"])
        self.assertEqual(pure_shaper["structural_amplitude_40_hz_um"], 0)
        self.assertEqual(pure_shaper["motor_ratio_to_matching_no_retiming"], 1)
        self.assertIn(delayed, result["amplification_cases"])
        self.assertIn(ideal, result["improvement_cases"])

    def test_signed_delta_threshold_holds_last_valid_value(self):
        estimator = CountVelocityEstimator()
        value, accepted = estimator.update(19)
        self.assertTrue(accepted)
        self.assertAlmostEqual(value, 0.19)
        for invalid in (20, -20, 100, -300):
            expected = 0.99 * value + 0.19
            value, accepted = estimator.update(invalid)
            self.assertFalse(accepted)
            self.assertEqual(estimator.held_delta, 19)
            self.assertAlmostEqual(value, expected)
        expected = 0.99 * value - 0.19
        value, accepted = estimator.update(-19)
        self.assertTrue(accepted)
        self.assertEqual(estimator.held_delta, -19)
        self.assertAlmostEqual(value, expected)

    def test_fractional_sampling_and_edge_tie_rule_at_large_ticks(self):
        start = 2**60 + 10
        edges = [(start, 1), (start + 3, 1), (start + 4, -1), (start + 10, 1)]
        grid_a = _snapshots(edges, start, start + 10, Fraction(10, 3), 0)
        self.assertEqual(list(grid_a), [1, 2, 1, 2])
        grid_b = _snapshots(
            edges, start, start + 11, Fraction(10, 3), Fraction(1, 4)
        )
        self.assertEqual(list(grid_b), [1, 1, 1, 2])

    def test_snapshot_buckets_change_at_equal_terminal_count(self):
        base = [(40, 1), (190, 1), (500, -1)]
        modified = [(60, 1), (200, 1), (490, -1)]
        result = receiver_study(
            {
                "A": {"stock": base, "candidate": modified},
                "B": {"stock": base, "candidate": list(base)},
            },
            clock_hz=1_000_000,
            horizon_ticks=(0, 3000),
        )
        a = result["schedule_comparisons"]["A"]
        b = result["schedule_comparisons"]["B"]
        rows = a["count_snapshot_sweep"]
        self.assertEqual(a["terminal_command_difference_steps"], 0)
        self.assertEqual(len(rows), 12)
        self.assertTrue(any(r["changed_delta_intervals"] > 0 for r in rows))
        self.assertTrue(any(r["changed_delta_intervals"] == 0 for r in rows))
        self.assertTrue(
            any(r["rms_filtered_difference_steps_per_sample"] > 0 for r in rows)
        )
        self.assertTrue(
            all(
                r["changed_delta_intervals"] == 0
                for r in b["count_snapshot_sweep"]
            )
        )
        projections_b = b["fixed_frequency_count_offset_projections"]
        self.assertTrue(
            all(r["projection_magnitude_steps"] == 0 for r in projections_b)
        )
        json.dumps(result, allow_nan=False)

    def test_fixed_frequency_count_offset_projection_matches_rectangle(self):
        a = {"stock": [(10, 1)], "candidate": [(20, 1)]}
        result = receiver_study({"A": a}, clock_hz=1000, horizon_ticks=(0, 100))
        channel = result["schedule_comparisons"]["A"]
        first = channel["fixed_frequency_count_offset_projections"][0]
        self.assertEqual(first["frequency_hz"], 22)
        omega = 2 * math.pi * 22
        expected = 40 * math.sin(omega * 0.005) / omega
        self.assertAlmostEqual(first["projection_magnitude_steps"], expected)
        self.assertAlmostEqual(
            first["complex_projection_steps"][0],
            -expected * math.cos(omega * 0.015),
        )

    def test_feedback_delay_has_distinct_stability_result(self):
        rows = receiver_study()["hypothetical_feedback_delay_sensitivity"]
        by_case = {(r["delay_samples"], r["gain"]): r for r in rows}
        self.assertTrue(by_case[1, 0.9]["model_asymptotically_stable"])
        self.assertFalse(by_case[2, 0.9]["model_asymptotically_stable"])
        critical = by_case[2, 0.9]["first_unit_circle_crossing_gain"]
        self.assertAlmostEqual(critical, (math.sqrt(5) - 1) / 2)

    def test_invalid_schedule_and_incomplete_horizon_are_rejected(self):
        bad = {"A": {"stock": [(6, 1), (1, -1)], "candidate": []}}
        with self.assertRaisesRegex(ValueError, "ascending and unwrapped"):
            receiver_study(bad, clock_hz=1_000_000)
        bad["A"]["stock"] = [(6, 1)]
        with self.assertRaisesRegex(ValueError, "contain all edges"):
            receiver_study(bad, clock_hz=1_000_000, horizon_ticks=(0, 5))
        with self.assertRaisesRegex(ValueError, "positive integer"):
            receiver_study(bad, clock_hz=1.0)

    def test_plot_is_a_standalone_svg(self):
        with TemporaryDirectory() as directory:
            svg = Path(directory) / "receiver.svg"
            write_comparison_plot(receiver_study(), svg)
            root = ElementTree.parse(svg).getroot()
            self.assertEqual(root.tag, "{http://www.w3.org/2000/svg}svg")
            text = " ".join(root.itertext())
            self.assertIn("Global RMS can hide motor amplification", text)
            self.assertIn("no fitted Shockwave receiver values", text)


if __name__ == "__main__":
    unittest.main()
