# Copyright (C) 2026 SWUF contributors
# This file may be distributed under the terms of the GNU GPLv3 license.
"""Focused controls for full-horizon admission and edge identity."""

from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from scripts.mcrib_shadow.__main__ import (
    AMPLITUDE,
    DEMO,
    compression_counterexample,
    evaluate,
    trace_for,
)
from scripts.mcrib_shadow.contracts import (
    Budget,
    Invalid,
    fixture_profile,
    load_json,
    seal_trace,
    signed_document,
    unwrap_ticks,
)
from scripts.mcrib_shadow.native import NativeSWUF, decode_runs
from scripts.mcrib_shadow.verifier import (
    check_operation_boundaries,
    differential,
    edge_sequence,
    request_edges,
    same_sequence,
    timing_margins,
)


class HorizonTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.native = NativeSWUF().__enter__()
        cls.addClassCleanup(cls.native.__exit__, None, None, None)
        cls.trace = trace_for(cls.native, "central", "fixture-test-revision")
        cls.profile = fixture_profile(cls.trace, ("A", "B", "C"), AMPLITUDE)

    def test_disabled_returns_exact_stock_and_never_calls_fitter(self):
        fitter = Mock(side_effect=AssertionError("disabled mode must not fit"))
        result = differential(self.trace, decode=decode_runs, fit=fitter)
        self.assertTrue(result["accepted"])
        self.assertTrue(result["disabled"])
        self.assertEqual(result["selected_sha256"], self.trace["sha256"])
        self.assertEqual(result["stock"], result["represented"])
        self.assertNotIn("candidate", result)
        fitter.assert_not_called()

    def test_three_lane_shadow_has_no_transport_and_preserves_extrusion(self):
        before = deepcopy(self.trace)
        with patch("socket.socket", side_effect=AssertionError("no transport")):
            result = evaluate(self.native, self.trace, self.profile, DEMO)
        self.assertTrue(result["accepted"])
        self.assertEqual(self.trace, before)
        self.assertEqual(result["trajectory"]["terminal"]["incremental_mm"], 0)
        self.assertGreater(result["trajectory"]["peak_incremental_mm"], 0)
        self.assertGreater(
            result["trajectory"]["extrusion"]["cartesian_displacement"][
                "peak_mm"
            ],
            0,
        )
        for axis, stock in result["stock"].items():
            got = result["represented"][axis]
            for key in (
                "direction_sha256",
                "net",
                "terminal",
                "reversals",
                "positive",
                "negative",
                "total",
            ):
                self.assertEqual(got[key], stock[key])
        e = self.trace["channels"]["E"]
        self.assertEqual(
            result["candidate"]["represented"]["E"],
            [tuple(r) for r in e["events"]],
        )
        self.assertEqual(result["candidate"]["numeric_runs"]["E"], e["runs"])

    def test_whole_horizon_rejects_late_or_unfit_candidate(self):
        first = self.trace["channels"]["A"]["events"][0][0]
        for budget, now, outcome in (
            (DEMO, first, "late_horizon"),
            (replace(DEMO, max_fit_error_ticks=0), None, "compression_error"),
            (replace(DEMO, max_run_growth=1), None, "compression_growth"),
        ):
            with self.subTest(outcome=outcome):
                got = evaluate(
                    self.native, self.trace, self.profile, budget, now
                )
                self.assertEqual(got["reasons"][0]["code"], outcome)
                self.assertEqual(got["rejected_horizons"], 1)
                self.assertEqual(got["selected_sha256"], self.trace["sha256"])
                self.assertNotIn("candidate", got)

    def test_inconsistent_stock_metadata_rejects_without_selecting_stock(self):
        trace = deepcopy(self.trace)
        trace["channels"]["A"]["direction_counts"]["positive"] += 1
        got = evaluate(self.native, seal_trace(trace), None, DEMO)
        self.assertEqual(got["selected"], "none")
        self.assertEqual(got["reasons"][0]["code"], "stock_direction_counts")

    def test_stale_and_non_finite_profiles_rejected(self):
        stale = signed_document({**self.profile, "phase_epoch": "wrong"})
        got = evaluate(self.native, self.trace, stale, DEMO)
        self.assertEqual(got["reasons"][0]["code"], "stale_phase_epoch")
        invalid = deepcopy(self.profile)
        invalid["channels"]["A"]["harmonics"]["positive"][0]["phase_rad"] = (
            float("nan")
        )
        got = evaluate(self.native, self.trace, invalid, DEMO)
        self.assertEqual(got["reasons"][0]["code"], "profile_checksum")
        invalid["channels"]["A"]["harmonics"]["positive"][0]["phase_rad"] = 0
        invalid["channels"]["A"]["harmonics"]["positive"][0]["order"] = 32
        got = evaluate(self.native, self.trace, signed_document(invalid), DEMO)
        self.assertEqual(got["reasons"][0]["code"], "profile_harmonic")

    def test_phase_wrap_and_low_speed_gates(self):
        raw = self.trace["channels"]["A"]
        ch = self.profile["channels"]["A"]
        shifted = deepcopy(ch)
        shifted["origin"]["count"] -= ch["electrical_steps"]
        events = [tuple(e) for e in raw["events"]]
        reference = lambda channel: request_edges(
            events,
            raw["initial_count"],
            channel,
            self.trace["nominal"],
            self.trace["clock_hz"],
            DEMO,
        )
        expected, gates = reference(ch)
        self.assertEqual(reference(shifted), (expected, gates))
        sparse = [(1_000_000 * k, 1) for k in range(1, 5)]
        slowed, slow_gates = request_edges(
            sparse, 0, ch, self.trace["nominal"], self.trace["clock_hz"], DEMO
        )
        self.assertEqual(slowed, sparse)
        self.assertEqual(slow_gates["low_speed"], 2)
        reversal = [(1000, 1), (2000, 1), (3000, -1), (4000, -1)]
        _, reverse_gates = request_edges(
            reversal, 0, ch, self.trace["nominal"],
            self.trace["clock_hz"], DEMO)
        self.assertEqual(reverse_gates["reversal"], 2)
        self.assertEqual(gates["boundary"], 2)

    def test_independent_boundary_baseline_and_stock_pair_filter(self):
        proof = self.native.reversal_counterexample()
        self.assertEqual(proof["stock_events"], [])
        self.assertEqual(len(proof["unsafe_pre_finalization_events"]), 2)
        stock = [(10, 1), (19, 1), (30, -1)]
        proposed = [(10, 1), (22, 1), (30, -1)]
        same_sequence(stock, proposed, "A")
        with self.assertRaisesRegex(Invalid, "operation_boundary_crossing"):
            check_operation_boundaries(stock, proposed, [{"tick": 20}], "A")

    def test_malformed_identity_and_latent_invalid_json(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "trace.json"
            for data, reason in (
                ('{"x":0,"x":1}', "duplicate_json_key"),
                ('{"x":NaN}', "non_finite_json"),
                ('{"x":1e999}', "non_finite_json"),
            ):
                path.write_text(data, encoding="utf-8")
                with self.assertRaisesRegex(Invalid, reason):
                    load_json(path)

    def test_candidate_decode_catches_compressor_spacing_despite_good_request(
        self,
    ):
        record = compression_counterexample(self.native)
        self.assertEqual(record["requested_min_margin_ticks"], 0)
        self.assertEqual(record["represented_min_spacing_ticks"], 5)
        self.assertEqual(record["detected"], "step_spacing")

    def test_signed_order_and_tick_quantization_controls(self):
        with self.assertRaisesRegex(Invalid, "nonmonotonic_ticks"):
            edge_sequence([(100, 1), (100, -1)], "A", 0, 1000)
        with self.assertRaisesRegex(Invalid, "direction_or_order"):
            same_sequence([(1, 1), (2, -1)], [(1, -1), (2, 1)], "A")
        with self.assertRaisesRegex(Invalid, "signed_cardinality"):
            same_sequence([(1, 1), (2, -1)], [], "A")
        unrounded = [100.6, 108.4]
        self.assertGreater(unrounded[1] - unrounded[0], 7.5)
        with self.assertRaisesRegex(Invalid, "step_spacing"):
            timing_margins(
                [(round(tick), 1) for tick in unrounded], Budget(), 0, "A"
            )
        with self.assertRaisesRegex(Invalid, "dir_setup_hold"):
            timing_margins([(100, 1), (115, -1)], Budget(), 0, "A")

    def test_rollover_and_ambiguous_clock_control(self):
        rollover = 1 << 32
        self.assertEqual(
            unwrap_ticks([rollover - 2, 4], rollover - 8),
            [rollover - 2, rollover + 4],
        )
        with self.assertRaisesRegex(Invalid, "clock_half_range"):
            unwrap_ticks([1 << 31], 0)
