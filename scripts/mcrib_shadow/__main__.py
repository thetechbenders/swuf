# Copyright (C) 2026 SWUF contributors
# This file may be distributed under the terms of the GNU GPLv3 license.
"""Executable offline McRib suite and bounded trace replay."""

import argparse
from dataclasses import replace
from pathlib import Path
import subprocess

from .contracts import (
    Budget,
    Invalid,
    load_json,
    fixture_profile,
    seal_trace,
    signed_document,
    write_json,
)
from .native import CASES, NativeSWUF, NativeError, decode_runs
from .receiver import receiver_study, write_comparison_plot
from .verifier import differential, timing_margins

ROOT = Path(__file__).resolve().parents[2]
# Demonstration ceilings chosen to expose both representable motion and
# rejection. They are deliberately unsuitable for grading real hardware.
DEMO = Budget(max_shift_ticks=800, max_run_growth=20.0)
AMPLITUDE = 0.012


def revision():
    return subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
    ).strip()


def trace_for(native, case, rev):
    trace = native.generate(case)
    trace["source_revision"] = rev
    trace["machine_id"] = "s1-pro-1.0.1.10-native-fixture"
    return seal_trace(trace)


def native_stock_proof(native, trace):
    """Refit finalized stock at zero error and prove every represented tick."""
    proof = {}
    for axis, row in trace["channels"].items():
        replay = native.fit(
            row["events"],
            clock_hz=trace["clock_hz"],
            origin_tick=trace["start_tick"],
            initial_count=row["initial_count"],
            max_error_ticks=0,
            freeze=True,
        )
        from_runs = decode_runs(
            replay["runs"],
            origin_tick=trace["start_tick"],
            initial_count=row["initial_count"],
        )
        if from_runs != row["events"]:
            raise Invalid("zero_error_stock_refit", axis)
        proof[axis] = {
            "identical_signed_edges_and_ticks": True,
            "edges": len(from_runs),
            "original_runs": len(row["runs"]),
            "replay_runs": len(replay["runs"]),
        }
    return proof


def evaluate(native, trace, profile, budget, now=None):
    return differential(
        trace,
        profile,
        decode=decode_runs,
        fit=native.fit,
        budget=budget,
        now_tick=now,
    )


def compression_counterexample(native):
    # These synthetic requested edges satisfy an 8-tick STEP envelope.
    edges = [(10000, 1), (10008, 1), (10016, 1), (10024, 1), (10043, 1)]
    row = native.fit(edges, clock_hz=1_000_000, max_error_ticks=12)
    actual = decode_runs(row["runs"])
    budget = Budget()
    planned = timing_margins(edges, budget, 0, "A")
    try:
        timing_margins(actual, budget, 0, "A")
    except Invalid as err:
        if err.reason != "step_spacing":
            raise
        return {
            "requested": edges,
            "represented": actual,
            "numeric_runs": row["runs"],
            "clock_hz": 1_000_000,
            "native_fit_tolerance_ticks": 12,
            "requested_min_margin_ticks": planned["minimum_step_margin_ticks"],
            "represented_min_spacing_ticks": min(
                b[0] - a[0] for a, b in zip(actual, actual[1:])
            ),
            "detected": err.reason,
        }
    raise Invalid("compression_negative_control_passed")


def ensure(result, accepted, reason=None):
    if result["accepted"] != accepted or (
        reason and [r["code"] for r in result["reasons"]] != [reason]
    ):
        raise Invalid(
            "unexpected_control_result",
            f"{accepted=}, {reason=}, got {result['reasons']}",
        )


def suite(native, target, rev):
    target.mkdir(parents=True, exist_ok=False)
    traces = {}
    records = {}
    receiver_lanes = None
    for case in CASES:
        t = traces[case] = trace_for(native, case, rev)
        write_json(target / f"stock-{case}.json", t)
        disabled = evaluate(native, t, None, DEMO)
        ensure(disabled, True)
        records[case] = {
            "disabled": disabled,
            "stock_replay": native_stock_proof(native, t),
        }
        # Some exact edge-boundary cases need zero error from the fitter.
        fixture_budget = (
            replace(DEMO, native_fit_ticks=0)
            if case in ("peripheral", "curved")
            else DEMO
        )
        axes_to_test = (
            [("A",), ("A", "B", "C")]
            if case == "central"
            else [("A", "B", "C")]
        )
        for axes in axes_to_test:
            tag = "one_channel" if len(axes) == 1 else "three_channels"
            profile = fixture_profile(t, axes, amplitude=AMPLITUDE)
            result = evaluate(native, t, profile, fixture_budget)
            ensure(result, True)
            if not any(
                row["represented_changed_edges"]
                for row in result["timing"].values()
            ):
                raise Invalid("positive_control_without_change", case)
            write_json(target / f"profile-{case}-{tag}.json", profile)
            write_json(
                target / f"candidate-{case}-{tag}.json", result["candidate"]
            )
            records[case][tag] = {
                a: b for a, b in result.items() if a != "candidate"
            }
            if case == "central" and tag == "three_channels":
                receiver_lanes = {
                    a: {
                        "stock": t["channels"][a]["events"],
                        "candidate": result["candidate"]["represented"][a],
                    }
                    for a in ("A", "B", "C")
                }
    ref = traces["central"]
    rollover = traces["rollover"]
    for a in ref["channels"]:
        a0, b0 = ref["start_tick"], rollover["start_tick"]
        seq_a = [(tick - a0, d) for tick, d in ref["channels"][a]["events"]]
        seq_b = [
            (tick - b0, d) for tick, d in rollover["channels"][a]["events"]
        ]
        if seq_a != seq_b:
            raise Invalid("rollover_control_mismatch", a)
    profile = fixture_profile(ref, ("A", "B", "C"), amplitude=AMPLITUDE)
    stale = signed_document({**profile, "phase_epoch": "other-epoch"})
    missing = seal_trace(
        {
            **ref,
            "channels": {a: v for a, v in ref["channels"].items() if a != "C"},
        }
    )
    no_boundary = seal_trace({**ref, "boundaries": []})
    bad_origin = signed_document(
        {
            **profile,
            "channels": {
                **profile["channels"],
                "A": {
                    **profile["channels"]["A"],
                    "origin": {"kind": "unanchored"},
                },
            },
        }
    )
    peripheral = traces["peripheral"]
    first = ref["channels"]["A"]["events"][0][0]
    controls = (
        ("late_callback", ref, profile, DEMO, first, "late_horizon"),
        ("stale_epoch", ref, stale, DEMO, None, "stale_phase_epoch"),
        (
            "invalid_phase_origin",
            ref,
            bad_origin,
            DEMO,
            None,
            "profile_phase_origin",
        ),
        (
            "incomplete_trace",
            missing,
            profile,
            DEMO,
            None,
            "incomplete_channel_set",
        ),
        (
            "missing_boundaries",
            no_boundary,
            profile,
            DEMO,
            None,
            "incomplete_operation_boundaries",
        ),
        (
            "unsatisfiable_spacing",
            ref,
            profile,
            replace(DEMO, step_high_ticks=1_000_000),
            None,
            "step_spacing",
        ),
        (
            "oversized_shift",
            ref,
            profile,
            replace(DEMO, max_shift_ticks=1),
            None,
            "excessive_correction",
        ),
        (
            "tight_queue_budget",
            ref,
            profile,
            replace(DEMO, max_run_growth=3.0),
            None,
            "compression_growth",
        ),
        (
            "tight_decode_tolerance",
            ref,
            profile,
            replace(DEMO, max_fit_error_ticks=0),
            None,
            "compression_error",
        ),
        (
            "compressed_boundary",
            peripheral,
            fixture_profile(peripheral, ("A",), amplitude=AMPLITUDE),
            DEMO,
            None,
            "boundary_edge_identity",
        ),
        (
            "unfavorable_conditioning",
            peripheral,
            fixture_profile(peripheral, ("A",), amplitude=AMPLITUDE),
            replace(DEMO, native_fit_ticks=0, condition_limit=6.0),
            None,
            "delta_conditioning",
        ),
        (
            "tight_cartesian_budget",
            ref,
            profile,
            replace(DEMO, max_cartesian_mm=0.001),
            None,
            "cartesian_error_budget",
        ),
        (
            "tight_extrusion_budget",
            ref,
            profile,
            replace(DEMO, max_extrusion_mm=0.001),
            None,
            "extrusion_alignment_budget",
        ),
    )
    negatives = {}
    for name, t, p, limit, now, why in controls:
        result = evaluate(native, t, p, limit, now)
        ensure(result, False, why)
        if "candidate" in result or result["selected"] == "candidate":
            raise Invalid("rejected_horizon_escaped", name)
        negatives[name] = result
    reversal = native.reversal_counterexample()
    if (
        reversal["stock_events"]
        or len(reversal["unsafe_pre_finalization_events"]) != 2
    ):
        raise Invalid("reversal_counterexample_missing")
    receiver = receiver_study(
        receiver_lanes,
        clock_hz=ref["clock_hz"],
        horizon_ticks=(ref["start_tick"], ref["end_tick"]),
    )
    write_comparison_plot(receiver, target / "receiver-comparison.svg")
    write_json(target / "receiver-results.json", receiver)
    write_json(
        target / "summary.json",
        {
            "source_revision": rev,
            "mode": "inert offline fixture, no transport",
            "native_source_sha256": native.source_hashes,
            "cases": records,
            "negative_controls": negatives,
            "rollover_relative_edge_identity": True,
            "compression_spacing_counterexample": compression_counterexample(
                native
            ),
            "pending_reversal_counterexample": reversal,
            "stock_phases": (
                "capture finalized stock",
                "differentiate represented",
            ),
            "receiver_result": "receiver-results.json",
        },
    )
    accepted = sum(len(x) - 2 for x in records.values())
    print(
        f"{len(records)} exact stock replays, "
        f"{accepted} accepted shadow schedules, "
        f"{len(negatives)} rejected horizons and two native counterexamples"
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("suite", help="run deterministic native controls")
    run.add_argument("out", type=Path, help="new output directory")
    cap = commands.add_parser("capture", help="capture a stock fixture")
    cap.add_argument("case", choices=CASES)
    cap.add_argument("trace", type=Path)
    profile = commands.add_parser(
        "fixture-profile", help="explicit synthetic profile"
    )
    profile.add_argument("trace", type=Path)
    profile.add_argument("output", type=Path)
    profile.add_argument("--axis", action="append", choices=("A", "B", "C"))
    replay = commands.add_parser(
        "replay", help="independently verify a stored trace"
    )
    replay.add_argument("trace", type=Path)
    replay.add_argument("output", type=Path)
    replay.add_argument("--profile", type=Path, help="omission means disabled")
    replay.add_argument(
        "--budget", type=Path, help="offline Budget JSON object"
    )
    args = parser.parse_args(argv)
    try:
        if args.command == "fixture-profile":
            a = tuple(args.axis or ("A",))
            if len(set(a)) != len(a):
                raise Invalid("duplicate_axis")
            write_json(
                args.output,
                fixture_profile(load_json(args.trace), a, amplitude=AMPLITUDE),
            )
            return 0
        rev = revision()
        with NativeSWUF(ROOT) as native:
            if args.command == "suite":
                suite(native, args.out, rev)
            elif args.command == "capture":
                write_json(args.trace, trace_for(native, args.case, rev))
            else:
                trace = load_json(args.trace)
                if (
                    not isinstance(trace, dict)
                    or trace.get("native_source_sha256") != native.source_hashes
                ):
                    raise Invalid("replay_source_hash_mismatch")
                p = load_json(args.profile) if args.profile else None
                if args.profile and not isinstance(p, dict):
                    raise Invalid("profile_document")
                b = Budget(**load_json(args.budget)) if args.budget else DEMO
                report = evaluate(native, trace, p, b)
                report["verifier_revision"] = rev
                write_json(args.output, report)
                return 0 if report["accepted"] else 2
    except (
        Invalid,
        NativeError,
        OSError,
        KeyError,
        TypeError,
        ValueError,
    ) as err:
        parser.exit(2, f"Offline verification stopped: {err}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
