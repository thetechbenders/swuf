"""Regression fixtures for stock C helper acquisition and compression."""

import copy
import unittest

from scripts.mcrib_shadow.native import (
    CASES,
    CHANNELS,
    NativeError,
    NativeSWUF,
    decode_runs,
)


class NativeMotionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture = NativeSWUF().__enter__()
        cls.addClassCleanup(cls.fixture.__exit__, None, None, None)
        cls.cases = {name: cls.fixture.generate(name) for name in CASES}

    def test_native_stock_replay_preserves_each_tick_and_signed_edge(self):
        counts = {
            "central": (1926, 1910, 226, 2002),
            "peripheral": (2373, 574, 1454, 1491),
            "curved": (920, 1406, 1435, 1887),
            "dense": (5873, 3132, 7073, 7316),
            "rollover": (1926, 1910, 226, 2002),
        }
        for case, trace in self.cases.items():
            for axis, cardinality in zip(CHANNELS, counts[case]):
                with self.subTest(case=case, axis=axis):
                    ch = trace["channels"][axis]
                    self.assertEqual(len(ch["events"]), cardinality)
                    self.assertEqual(
                        ch["events"],
                        decode_runs(
                            ch["runs"], origin_tick=trace["start_tick"]
                        ),
                    )
                    self.assertAlmostEqual(
                        ch["origin_position_mm"]
                        + ch["terminal_count"] * ch["step_mm"],
                        ch["solver_terminal_position_mm"],
                        places=8,
                    )
                    got = self.fixture.fit(
                        ch["events"],
                        clock_hz=trace["clock_hz"],
                        origin_tick=trace["start_tick"],
                        max_error_ticks=0,
                    )
                    self.assertEqual(got["events"], ch["events"])
                    self.assertEqual(
                        got["direction_counts"], ch["direction_counts"]
                    )
                    self.assertEqual(
                        got["terminal_count"], ch["terminal_count"]
                    )
                    self.assertEqual(
                        got["direction_transitions"],
                        ch["direction_transitions"],
                    )

    def test_native_generation_repeatable_and_rollover_translation_exact(self):
        center = self.cases["central"]
        wrapped = self.cases["rollover"]
        self.assertEqual(center, self.fixture.generate("central"))
        self.assertLess(wrapped["start_tick"], 2**32)
        self.assertGreater(wrapped["end_tick"], 2**32)
        for axis in CHANNELS:
            events = wrapped["channels"][axis]["events"]
            self.assertLess(events[0][0], 2**32)
            self.assertGreater(events[-1][0], 2**32)
            translated = [[t - wrapped["start_tick"], s] for t, s in events]
            self.assertEqual(translated, center["channels"][axis]["events"])

    def test_stock_pending_reversal_counterexample_and_frozen_fit(self):
        proof = self.fixture.reversal_counterexample()
        self.assertEqual(proof["stock_events"], [])
        self.assertEqual(
            proof["unsafe_pre_finalization_events"],
            [[1_000_000, 1], [1_007_501, -1]],
        )
        self.assertEqual(proof["finalize_first_events"], [])
        self.assertTrue(proof["both_net_steps"])
        committed = self.fixture.fit(
            proof["stock_proposed_pair"], initial_count=13
        )
        self.assertEqual(committed["events"], proof["stock_proposed_pair"])
        self.assertEqual(committed["terminal_count"], 13)

    def test_stock_compression_can_violate_feasible_requested_spacing(self):
        ticks = [10000, 10008, 10016, 10024, 10043]
        requested = [[tick, 1] for tick in ticks]
        got = self.fixture.fit(
            requested, clock_hz=1_000_000, max_error_ticks=12
        )
        represented = [tick for tick, _ in got["events"]]
        self.assertEqual(represented, [9991, 10007, 10012, 10023, 10040])
        self.assertEqual(min(b - a for a, b in zip(ticks, ticks[1:])), 8)
        self.assertEqual(
            min(b - a for a, b in zip(represented, represented[1:])), 5
        )

    def test_bad_runs_and_nonmonotone_inputs_fail_without_output(self):
        runs = copy.deepcopy(self.cases["central"]["channels"]["A"]["runs"])
        runs[0]["last_clock"] += 1
        with self.assertRaisesRegex(NativeError, "decoded last clock"):
            decode_runs(runs)
        ambiguous = [
            {
                "first_clock": 2**30,
                "last_clock": 2**31,
                "step_count": 2,
                "interval": 2**30,
                "add": 0,
                "start_position": 0,
            }
        ]
        with self.assertRaisesRegex(NativeError, "last clock"):
            decode_runs(ambiguous)
        with self.assertRaisesRegex(NativeError, "event tick"):
            self.fixture.fit([[100, 1], [99, 1]])
        with self.assertRaisesRegex(NativeError, "event direction"):
            self.fixture.fit([[100, 0]])
        with self.assertRaisesRegex(NativeError, "event tick"):
            self.fixture.fit([[2**31, 1]])

    def test_native_extruder_schedule_uses_active_pressure_advance(self):
        trace = self.cases["central"]
        extruder = trace["channels"]["E"]
        self.assertEqual(trace["pressure_advance"]["advance_seconds"], 0.035)
        self.assertGreater(extruder["direction_counts"]["negative"], 0)
        self.assertGreater(extruder["direction_counts"]["positive"], 0)
        self.assertLess(len(extruder["runs"]), len(extruder["events"]))

    def test_native_link_has_no_serial_or_transmit_queue(self):
        for symbol in (
            "serialqueue_alloc",
            "serialqueue_send",
            "steppersync_alloc",
            "steppersync_finalize_gen_steps",
        ):
            self.assertFalse(hasattr(self.fixture._lib, symbol))


if __name__ == "__main__":
    unittest.main()
