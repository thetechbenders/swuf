"""Deterministic differential trajectory and extrusion fixtures."""

import math
import unittest

from scripts.mcrib_shadow.trajectory import (
    CHANNELS,
    DeltaGeometry,
    compare_trajectories,
)


def schedule(**tracks):
    return {axis: tracks.get(axis, []) for axis in CHANNELS}


def compare(
    stock,
    candidate,
    *,
    geometry=None,
    start=0,
    end=10,
    nominal=(),
    extruder_step_distance=None,
):
    return compare_trajectories(
        stock,
        candidate,
        geometry=geometry or DeltaGeometry.flsun_s1_pro_fixture((0, 0, 0)),
        initial_counts={axis: 0 for axis in CHANNELS},
        start_tick=start,
        end_tick=end,
        tick_hz=1_000_000,
        nominal=nominal,
        extruder_step_distance=extruder_step_distance,
    )


class DeltaTrajectoryTests(unittest.TestCase):
    def test_attributed_geometry_round_trips_center_and_peripheral_origin(self):
        for position in ((0, 0, 0), (100, -100, 25), (0, -165, 30)):
            with self.subTest(position=position):
                geometry = DeltaGeometry.flsun_s1_pro_fixture(position)
                result = compare(schedule(), schedule(), geometry=geometry)
                for actual, expected in zip(
                    result["terminal"]["stock_xyz_mm"], position
                ):
                    self.assertAlmostEqual(actual, expected, places=9)
                self.assertEqual(result["peak_incremental_mm"], 0.0)
                self.assertEqual(result["rms_incremental_mm"], 0.0)
                self.assertFalse(result["conditioning"]["exceeded"])
                self.assertIn("1.0.1.10", result["geometry_provenance"])

    def test_rollover_equal_tick_extrusion_and_final_position_are_distinct(
        self,
    ):
        start = (1 << 32) - 3
        b = [(start + 3, 1), (start + 8, -1)]
        e = [(start + 3, 1), (start + 5, 1)]
        stock = schedule(A=b, B=b, E=e)
        candidate = schedule(A=[(start + 5, 1), (start + 8, -1)], B=b, E=e)
        nominal = [(start, 0, 0, 0), (start + 10, 1, 0, 0)]
        result = compare(
            stock,
            candidate,
            start=start,
            end=start + 10,
            nominal=nominal,
            extruder_step_distance=0.002,
        )
        self.assertGreater(result["peak_incremental_mm"], 0)
        self.assertAlmostEqual(
            result["rms_incremental_mm"],
            result["peak_incremental_mm"] * math.sqrt(0.2),
        )
        self.assertEqual(
            result["transient_tower_count_skew"], {"A": 1, "B": 0, "C": 0}
        )
        self.assertEqual(result["terminal"]["incremental_mm"], 0.0)
        self.assertEqual(
            result["terminal"]["stock_counts"],
            result["terminal"]["candidate_counts"],
        )
        self.assertGreater(
            result["by_stock_tower_direction"]["A"]["forward"]["peak_mm"], 0
        )
        self.assertEqual(
            result["by_stock_tower_direction"]["A"]["reverse"]["peak_mm"], 0
        )
        extruder = result["extrusion"]
        self.assertEqual(extruder["stock_edges"], 2)
        self.assertTrue(extruder["schedule_equal"])
        self.assertEqual(extruder["changed_coincident_tower_counts"], 1)
        self.assertEqual(extruder["stock_commanded_extrusion_mm"], 0.004)
        self.assertEqual(
            extruder["cartesian_displacement"]["peak_mm"],
            result["peak_incremental_mm"],
        )
        a = extruder["along_path_progress_difference"]["peak_mm"]
        b = extruder["cross_path"]["peak_mm"]
        self.assertAlmostEqual(math.hypot(a, b), result["peak_incremental_mm"])

    def test_unequal_ending_counts_are_measured_not_assumed_equal(self):
        result = compare(schedule(A=[(9, 1)]), schedule())
        self.assertEqual(result["terminal"]["stock_counts"]["A"], 1)
        self.assertEqual(result["terminal"]["candidate_counts"]["A"], 0)
        self.assertGreater(result["terminal"]["incremental_mm"], 0)

    def test_unfavorable_conditioning_is_reported_separately(self):
        geometry = DeltaGeometry.flsun_s1_pro_fixture((0, -195, 30))
        result = compare(schedule(), schedule(), geometry=geometry)
        self.assertTrue(result["conditioning"]["exceeded"])
        self.assertGreater(result["conditioning"]["peak_stock"], 10)
        self.assertEqual(result["peak_incremental_mm"], 0)

    def test_nominal_dwell_has_no_projected_progress(self):
        result = compare(
            schedule(A=[(2, 1)], E=[(3, 1)]),
            schedule(A=[(4, 1)], E=[(3, 1)]),
            nominal=[(0, 0, 0, 0), (10, 0, 0, 0)],
        )
        self.assertGreater(result["peak_incremental_mm"], 0)
        self.assertIsNone(result["along_path"]["peak_mm"])
        self.assertIsNone(
            result["extrusion"]["along_path_progress_difference"]["peak_mm"]
        )

    def test_nominal_knot_preserves_projected_rms_when_no_edge_at_knot(self):
        result = compare(
            schedule(A=[(2, 1)]),
            schedule(A=[(8, 1)]),
            nominal=[(0, 0, 0, 0), (5, 1, 0, 0), (10, 1, 0, 0)],
        )
        along = result["along_path"]
        self.assertAlmostEqual(
            along["rms_mm"], along["peak_mm"] * math.sqrt(3 / 5)
        )

    def test_no_real_delta_intersection_rejects_command_geometry(self):
        geometry = DeltaGeometry.flsun_s1_pro_fixture((0, 0, 0))
        with self.assertRaisesRegex(ValueError, "intersection|branch"):
            compare_trajectories(
                schedule(),
                schedule(),
                geometry=geometry,
                initial_counts={"A": 100_000, "B": 0, "C": 0, "E": 0},
                start_tick=0,
                end_tick=10,
                tick_hz=1_000_000,
            )

    def test_invalid_geometry_and_incomplete_schedule_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "finite"):
            DeltaGeometry.flsun_s1_pro_fixture((math.inf, 0, 0))
        with self.assertRaisesRegex(ValueError, "noncollinear"):
            DeltaGeometry.from_delta(
                100, (0, 0, 180), (200,) * 3, (0.01,) * 3, (0, 0, 0)
            )
        with self.assertRaisesRegex(ValueError, "require"):
            compare({"A": [], "B": [], "C": []}, schedule())
        with self.assertRaisesRegex(ValueError, "increase"):
            compare(schedule(A=[(2, 1), (2, -1)]), schedule())
        with self.assertRaisesRegex(ValueError, "sign"):
            compare(schedule(A=[(2, 0)]), schedule())
        with self.assertRaisesRegex(ValueError, "span"):
            compare(
                schedule(), schedule(), nominal=[(1, 0, 0, 0), (10, 1, 0, 0)]
            )

    def test_native_trajectory_geometry_identity_and_extrusion(self):
        from scripts.mcrib_shadow.native import CASES, NativeSWUF

        with NativeSWUF() as native:
            for case in CASES:
                with self.subTest(case=case):
                    trace = native.generate(case)
                    geometry = DeltaGeometry.from_fixture_metadata(
                        trace["geometry"]
                    )
                    stock = {
                        axis: lane["events"]
                        for axis, lane in trace["channels"].items()
                    }
                    counts = {
                        axis: lane["initial_count"]
                        for axis, lane in trace["channels"].items()
                    }
                    nominal = trace["nominal"]
                    actuators = trace["nominal_actuators"]
                    self.assertEqual(len(nominal), len(actuators))
                    for xyz, towers in zip(nominal, actuators):
                        self.assertEqual(xyz[0], towers[0])
                        expected = geometry.actuator_heights(xyz[1:])
                        for actual, reference in zip(towers[1:], expected):
                            self.assertAlmostEqual(actual, reference, places=9)
                    result = compare_trajectories(
                        stock,
                        stock,
                        geometry=geometry,
                        initial_counts=counts,
                        start_tick=trace["start_tick"],
                        end_tick=trace["end_tick"],
                        tick_hz=trace["clock_hz"],
                        nominal=nominal,
                        extruder_step_distance=trace["channels"]["E"][
                            "step_mm"
                        ],
                    )
                    self.assertEqual(result["peak_incremental_mm"], 0)
                    self.assertEqual(result["rms_incremental_mm"], 0)
                    self.assertEqual(
                        result["extrusion"]["stock_edges"], len(stock["E"])
                    )
                    self.assertGreater(len(stock["E"]), 0)
                    self.assertEqual(
                        result["extrusion"]["changed_coincident_tower_counts"],
                        0,
                    )
                    self.assertIn("1.0.1.10", result["geometry_provenance"])

    def test_changed_extrusion_schedule_is_not_hidden(self):
        result = compare(schedule(E=[(3, 1)]), schedule(E=[(4, 1)]))
        self.assertFalse(result["extrusion"]["schedule_equal"])
        self.assertEqual(result["extrusion"]["stock_edges"], 1)
        self.assertEqual(result["terminal"]["incremental_mm"], 0)


if __name__ == "__main__":
    unittest.main()
