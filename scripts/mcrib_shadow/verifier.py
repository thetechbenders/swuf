# Copyright (C) 2026 SWUF contributors
# This file may be distributed under the terms of the GNU GPLv3 license.
"""Differential verification over a complete offline clock horizon."""

from bisect import bisect_right
from dataclasses import asdict
import math

from .contracts import (
    Budget,
    CHANNELS,
    HALF_CLOCK,
    Invalid,
    SCHEMA,
    finite,
    identity,
    integer,
    unwrap_ticks,
    validate_profile,
    verify_document,
)
from .trajectory import DeltaGeometry, compare_trajectories


def edge_sequence(pairs, axis, start, end):
    if not isinstance(pairs, (list, tuple)):
        raise Invalid("incomplete_edge_list", axis)
    result = []
    previous = None
    for k, event in enumerate(pairs):
        where = f"{axis}[{k}]"
        if not isinstance(event, (list, tuple)) or len(event) != 2:
            raise Invalid("incomplete_edge", where)
        tick, sign = event
        if not integer(tick) or tick < start or tick > end:
            raise Invalid("edge_outside_horizon", where)
        if type(sign) is not int or sign not in (-1, 1):
            raise Invalid("edge_sign", where)
        if previous is not None and previous >= tick:
            raise Invalid("nonmonotonic_ticks", where)
        result.append((tick, sign))
        previous = tick
    return result


def edge_identity(events, initial):
    pos = sum(sign == 1 for _, sign in events)
    neg = len(events) - pos
    return {
        "total": len(events),
        "positive": pos,
        "negative": neg,
        "net": pos - neg,
        "terminal": initial + pos - neg,
        "direction_sha256": identity([sign for _, sign in events]),
        "edge_sha256": identity(events),
        "reversals": sum(a[1] != b[1] for a, b in zip(events, events[1:])),
    }


def stock_reference(trace, decode):
    verify_document(trace, "stock_trace_checksum")
    if (
        trace.get("schema") != SCHEMA
        or trace.get("transport") != "none"
        or trace.get("operation") != "offline_motion"
    ):
        raise Invalid("inert_trace_required")
    if not isinstance(trace.get("source_revision"), str) or not isinstance(
        trace.get("phase_epoch"), str
    ):
        raise Invalid("trace_provenance")
    start, end = trace.get("start_tick"), trace.get("end_tick")
    if (
        not integer(trace.get("clock_hz"), 1)
        or not integer(start)
        or not integer(end)
        or not 0 < end - start < HALF_CLOCK
    ):
        raise Invalid("horizon_or_clock")
    sources = trace.get("channels")
    if not isinstance(sources, dict) or set(sources) != set(CHANNELS):
        raise Invalid("incomplete_channel_set")
    geometry = trace.get("geometry")
    if not isinstance(geometry, dict):
        raise Invalid("missing_geometry")
    distances = geometry.get("step_distances_mm")
    if not isinstance(distances, dict) or set(distances) != set(CHANNELS):
        raise Invalid("stock_step_geometry")
    nominal = trace.get("nominal")
    if not isinstance(nominal, list) or len(nominal) < 2:
        raise Invalid("incomplete_nominal_path")
    for i, entry in enumerate(nominal):
        if (
            not isinstance(entry, (tuple, list))
            or len(entry) != 4
            or not integer(entry[0])
            or not start <= entry[0] <= end
            or (i and entry[0] <= nominal[i - 1][0])
            or not all(finite(v) for v in entry[1:])
        ):
            raise Invalid("invalid_nominal_path", str(i))
    if nominal[0][0] != start or nominal[-1][0] != end:
        raise Invalid("incomplete_nominal_boundaries")
    boundaries = trace.get("boundaries")
    if (
        not isinstance(boundaries, list)
        or len(boundaries) < 2
        or any(
            not isinstance(b, dict)
            or not integer(b.get("tick"))
            or not isinstance(b.get("kind"), str)
            for b in boundaries
        )
        or boundaries[0] != {"kind": "horizon_start", "tick": start}
        or boundaries[-1] != {"kind": "horizon_end", "tick": end}
        or any(
            a["tick"] > b["tick"] for a, b in zip(boundaries, boundaries[1:])
        )
    ):
        raise Invalid("incomplete_operation_boundaries")
    segments = trace.get("trajectory")
    if (
        not isinstance(segments, list)
        or not segments
        or any(
            not isinstance(s, dict)
            or not integer(s.get("start_tick"))
            or not integer(s.get("end_tick"))
            or not start <= s["start_tick"] < s["end_tick"] <= end
            for s in segments
        )
        or any(
            a["end_tick"] != b["start_tick"]
            for a, b in zip(segments, segments[1:])
        )
    ):
        raise Invalid("incomplete_trajectory_segments")
    expected_boundaries = [
        {"kind": "move_start", "tick": segments[0]["start_tick"]},
        *({"kind": "junction", "tick": s["start_tick"]} for s in segments[1:]),
        {"kind": "move_end", "tick": segments[-1]["end_tick"]},
    ]
    if boundaries[1:-1] != expected_boundaries:
        raise Invalid("incomplete_operation_boundaries")
    stock = {}
    identities = {}
    for axis, source in sources.items():
        if (
            not isinstance(source, dict)
            or type(source.get("initial_count")) is not int
            or not finite(source.get("step_mm"))
            or source["step_mm"] <= 0
            or not isinstance(source.get("runs"), list)
        ):
            raise Invalid("incomplete_channel_metadata", axis)
        edges = edge_sequence(source.get("events"), axis, start, end)
        try:
            decoded = edge_sequence(
                decode(
                    source["runs"],
                    origin_tick=start,
                    initial_count=source["initial_count"],
                ),
                axis,
                start,
                end,
            )
        except (
            KeyError,
            IndexError,
            TypeError,
            ValueError,
            OverflowError,
        ) as err:
            raise Invalid("stock_decode_failed", axis) from err
        if decoded != edges:
            raise Invalid("stock_decode_identity", axis)
        words = [tick & 0xFFFFFFFF for tick, _ in edges]
        if unwrap_ticks(words, start) != [tick for tick, _ in edges]:
            raise Invalid("stock_clock_round_trip", axis)
        stock[axis] = edges
        identities[axis] = edge_identity(edges, source["initial_count"])
        if source.get("terminal_count") != identities[axis]["terminal"]:
            raise Invalid("stock_terminal_count", axis)
        recorded_counts = source.get("direction_counts")
        expected_counts = {
            k: identities[axis][k] for k in ("positive", "negative")
        }
        if recorded_counts != expected_counts:
            raise Invalid("stock_direction_counts", axis)
        transitions = [
            [tick, sign]
            for i, (tick, sign) in enumerate(edges)
            if not i or edges[i - 1][1] != sign
        ]
        if transitions != source.get("direction_transitions"):
            raise Invalid("stock_direction_transitions", axis)
        if distances[axis] != source["step_mm"]:
            raise Invalid("stock_step_geometry", axis)
    return stock, identities


def request_edges(events, initial, channel, nominal, hz, budget):
    """Apply original harmonic phase delay after stock reversal filtering."""
    flags = {"boundary": 0, "reversal": 0, "low_speed": 0}
    reverse_guard = set()
    for k, (a, b) in enumerate(zip(events, events[1:])):
        if a[1] != b[1]:
            reverse_guard.update(range(max(0, k - 2), min(len(events), k + 4)))
    for _, *xyz in nominal:
        if any(
            not b[0] <= v <= b[1] for v, b in zip(xyz, channel["position_mm"])
        ):
            raise Invalid("outside_profile_position")
    speed_min, speed_max = channel["speed_mm_s"]
    count = initial
    result = []
    for k, (tick, sign) in enumerate(events):
        shift = 0
        origin = channel["origin"]
        # This synthetic integer phase progresses even through intentionally
        # excluded edges. It is never interpreted as measured rotor phase.
        count += sign
        j = (
            origin["phase_index"]
            + channel["direction_convention"] * (count - origin["count"])
        ) % channel["electrical_steps"]
        if not k or k == len(events) - 1:
            flags["boundary"] += 1
        elif k in reverse_guard:
            flags["reversal"] += 1
        else:
            previous_gap = tick - events[k - 1][0]
            next_gap = events[k + 1][0] - tick
            period = (previous_gap + next_gap) / 2
            speed = hz * channel["step_mm"] / period
            if speed > speed_max:
                raise Invalid("outside_profile_speed")
            if speed < speed_min:
                flags["low_speed"] += 1
            else:
                phase = math.tau * j / channel["electrical_steps"]
                terms = channel["harmonics"][
                    "positive" if sign > 0 else "negative"
                ]
                perturbation = sum(
                    t["amplitude_step"]
                    * math.sin(t["order"] * phase + t["phase_rad"])
                    for t in terms
                )
                # A positive spatial correction advances a positive step.
                fade = min(1.0, (speed - speed_min) / speed_min)
                shift = round(-sign * perturbation * period * fade)
                limit = min(
                    budget.max_shift_ticks, 0.25 * min(previous_gap, next_gap)
                )
                if abs(shift) > limit:
                    raise Invalid("excessive_correction", str(k))
        result.append((tick + shift, sign))
    return result, flags


def timing_margins(events, budget, now_tick, axis):
    step, hold, setup = [], [], []
    if events and events[0][0] - now_tick < budget.lead_ticks:
        raise Invalid("late_horizon", axis)
    for k, (a, b) in enumerate(zip(events, events[1:])):
        gap = b[0] - a[0]
        step.append(gap - budget.step_high_ticks - budget.step_low_ticks)
        if step[-1] < 0:
            raise Invalid("step_spacing", f"{axis}[{k + 1}]")
        if a[1] != b[1]:
            # The trace observes the logical sign. This is a feasible
            # DIR edge, not a claim about on-device scheduling of that signal.
            dir_at = a[0] + max(budget.dir_hold_ticks, budget.step_high_ticks)
            hold.append(dir_at - a[0] - budget.dir_hold_ticks)
            setup.append(b[0] - dir_at - budget.dir_setup_ticks)
            if setup[-1] < 0:
                raise Invalid("dir_setup_hold", f"{axis}[{k + 1}]")
    return {
        "minimum_step_margin_ticks": min(step, default=None),
        "minimum_dir_setup_margin_ticks": min(setup, default=None),
        "minimum_dir_hold_margin_ticks": min(hold, default=None),
        "first_edge_lead_margin_ticks": events[0][0]
        - now_tick
        - budget.lead_ticks
        if events
        else None,
    }


def same_sequence(reference, proposed, axis):
    if len(reference) != len(proposed):
        raise Invalid("signed_cardinality", axis)
    if any(a[1] != b[1] for a, b in zip(reference, proposed)):
        raise Invalid("direction_or_order", axis)
    if reference and (
        reference[0] != proposed[0] or reference[-1] != proposed[-1]
    ):
        raise Invalid("boundary_edge_identity", axis)


def check_operation_boundaries(stock, proposed, boundaries, axis):
    nominal_ticks = [tick for tick, _ in stock]
    candidate_ticks = [tick for tick, _ in proposed]
    for boundary in boundaries:
        tick = boundary["tick"]
        if bisect_right(nominal_ticks, tick) != bisect_right(
            candidate_ticks, tick
        ):
            raise Invalid("operation_boundary_crossing", f"{axis}@{tick}")


def changes(one, other):
    return sum(a != b for a, b in zip(one, other)) + abs(len(one) - len(other))


def timing_changes(stock, wanted, actual):
    requested = [b[0] - a[0] for a, b in zip(stock, wanted)]
    represented = [b[0] - a[0] for a, b in zip(stock, actual)]
    error = [b[0] - a[0] for a, b in zip(wanted, actual)]
    return {
        "requested_changed_edges": sum(x != 0 for x in requested),
        "represented_changed_edges": sum(x != 0 for x in represented),
        "peak_requested_shift_ticks": max(map(abs, requested), default=0),
        "peak_represented_shift_ticks": max(map(abs, represented), default=0),
        "peak_fit_error_ticks": max(map(abs, error), default=0),
        "rms_fit_error_ticks": (
            math.sqrt(sum(n * n for n in error) / len(error)) if error else 0.0
        ),
    }


def differential(
    trace, profile=None, *, decode, fit=None, budget=Budget(), now_tick=None
):
    """Validate before selecting a complete offline schedule.

    fit takes signed unwrapped integer edges and returns inert run records.
    decode independently expands runs. Selection has no executable output.
    """
    metadata = trace if isinstance(trace, dict) else {}
    report = {
        "inert": True,
        "budget_unqualified_for_hardware": True,
        "budgets": asdict(budget),
        "selected": "none",
        "accepted": False,
        "rejected_horizons": 0,
        "rejected_event_count": 0,
        "reasons": [],
        "trace_sha256": metadata.get("sha256"),
        "profile_sha256": profile.get("sha256")
        if isinstance(profile, dict)
        else None,
        "source_revision": metadata.get("source_revision"),
    }
    requested, represented, candidate_runs, fitting = {}, {}, {}, {}
    stock = {}
    try:
        stock, identity_by_axis = stock_reference(trace, decode)
        report["selected"] = "stock"
        report["stock"] = identity_by_axis
        if profile is None:
            report.update(
                accepted=True,
                disabled=True,
                selected_sha256=trace["sha256"],
                represented=identity_by_axis,
                timing={
                    axis: timing_changes(edges, edges, edges)
                    for axis, edges in stock.items()
                },
            )
            return report
        report["disabled"] = False
        report["source_uses_native_replay"] = True
        if fit is None:
            raise Invalid("missing_native_fitter")
        profiles = validate_profile(trace, profile)
        start, end, hz = (
            trace[k] for k in ("start_tick", "end_tick", "clock_hz")
        )
        when = start if now_tick is None else now_tick
        if not integer(when):
            raise Invalid("callback_clock")
        report["admission_tick"] = when
        report["requested_gates"] = {}
        for axis, edges in stock.items():
            source = trace["channels"][axis]
            if axis in profiles:
                proposed, gate = request_edges(
                    edges,
                    source["initial_count"],
                    profiles[axis],
                    trace["nominal"],
                    hz,
                    budget,
                )
                report["requested_gates"][axis] = gate
            else:
                proposed = edges.copy()
            requested[axis] = proposed
            checked = edge_sequence(proposed, axis, start, end)
            same_sequence(edges, checked, axis)
            check_operation_boundaries(
                edges, checked, trace["boundaries"], axis
            )
            timing_margins(checked, budget, when, axis)
        for axis, edges in stock.items():
            source = trace["channels"][axis]
            wanted = requested[axis]
            if edges == wanted:
                runs = source["runs"]
                actual = edges
            else:
                try:
                    fitted = fit(
                        wanted,
                        clock_hz=hz,
                        max_error_ticks=budget.native_fit_ticks,
                        origin_tick=start,
                        initial_count=source["initial_count"],
                        freeze=True,
                    )
                    runs = fitted["runs"]
                    actual = edge_sequence(
                        decode(
                            runs,
                            origin_tick=start,
                            initial_count=source["initial_count"],
                        ),
                        axis,
                        start,
                        end,
                    )
                except Invalid:
                    raise
                except (
                    ValueError,
                    TypeError,
                    OverflowError,
                    KeyError,
                    IndexError,
                ) as err:
                    raise Invalid("native_fit_failed", axis) from err
            represented[axis] = actual
            candidate_runs[axis] = runs
            same_sequence(edges, actual, axis)
            check_operation_boundaries(edges, actual, trace["boundaries"], axis)
            row = timing_changes(edges, wanted, actual)
            fitting[axis] = row
            row.update(
                {
                    "stock_run_count": len(source["runs"]),
                    "candidate_run_count": len(runs),
                }
            )
            if row["peak_fit_error_ticks"] > budget.max_fit_error_ticks:
                raise Invalid("compression_error", axis)
            if row["peak_represented_shift_ticks"] > budget.max_shift_ticks:
                raise Invalid("compressed_excessive_correction", axis)
            if wanted != edges and actual == edges:
                raise Invalid("compression_erased_correction", axis)
            if len(runs) > max(1, len(source["runs"])) * budget.max_run_growth:
                raise Invalid("compression_growth", axis)
            try:
                row.update(timing_margins(actual, budget, when, axis))
            except Invalid as err:
                raise Invalid("compressed_" + err.reason, err.location) from err
            words = [tick & 0xFFFFFFFF for tick, _ in actual]
            if unwrap_ticks(words, start) != [tick for tick, _ in actual]:
                raise Invalid("candidate_clock_round_trip", axis)
        if (
            represented["E"] != stock["E"]
            or candidate_runs["E"] != trace["channels"]["E"]["runs"]
        ):
            raise Invalid("extruder_schedule_changed")
        report["represented"] = {
            axis: edge_identity(edges, trace["channels"][axis]["initial_count"])
            for axis, edges in represented.items()
        }
        try:
            geometry = DeltaGeometry.from_fixture_metadata(
                trace["geometry"], conditioning_limit=budget.condition_limit
            )
            trajectory = compare_trajectories(
                stock,
                represented,
                geometry=geometry,
                initial_counts={
                    a: trace["channels"][a]["initial_count"] for a in CHANNELS
                },
                start_tick=start,
                end_tick=end,
                tick_hz=hz,
                nominal=trace["nominal"],
                extruder_step_distance=trace["channels"]["E"]["step_mm"],
                pressure_advance=(
                    str(trace["pressure_advance"])
                    if trace.get("pressure_advance")
                    else "not represented in the supplied evidence"
                ),
            )
        except (ValueError, TypeError, KeyError, OverflowError) as err:
            raise Invalid("trajectory_geometry", str(err)) from err
        report["trajectory"] = trajectory
        check_trajectory(trajectory, budget)
        report["accepted"] = True
        report["selected"] = "candidate"
        report["selected_sha256"] = identity(candidate_runs)
        # A successful result contains inert numerical records. Failure
        # discards the whole set instead of mixing nominal and candidate edges.
        report["candidate"] = {
            "requested": requested,
            "represented": represented,
            "numeric_runs": candidate_runs,
        }
    except Invalid as exc:
        report["reasons"].append({"code": exc.reason, "location": exc.location})
        report["rejected_horizons"] = 1
        if "represented" not in report:
            report["represented"] = {
                axis: edge_identity(
                    edges, trace["channels"][axis]["initial_count"]
                )
                for axis, edges in represented.items()
            }
        report["rejected_event_count"] = sum(
            changes(stock[a], e) for a, e in requested.items() if a in stock
        )
        if report["selected"] == "stock":
            report["selected_sha256"] = trace["sha256"]
    report["timing"] = fitting
    report["requested_event_counts"] = {a: len(e) for a, e in requested.items()}
    report["candidate_event_counts"] = {
        a: len(e) for a, e in represented.items()
    }
    return report


def check_trajectory(trajectory, budget):
    if trajectory["conditioning"]["exceeded"]:
        raise Invalid("delta_conditioning")
    if trajectory["peak_incremental_mm"] > budget.max_cartesian_mm:
        raise Invalid("cartesian_error_budget")
    e_peak = trajectory["extrusion"]["cartesian_displacement"]["peak_mm"]
    if e_peak is not None and e_peak > budget.max_extrusion_mm:
        raise Invalid("extrusion_alignment_budget")
    if (
        max(trajectory["transient_tower_count_skew"].values())
        > budget.max_tower_skew_steps
    ):
        raise Invalid("tower_skew_budget")
    if trajectory["terminal"]["incremental_mm"] > 1e-9:
        raise Invalid("terminal_cartesian_identity")
