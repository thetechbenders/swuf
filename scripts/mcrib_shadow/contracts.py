# Copyright (C) 2026 SWUF contributors
# This file may be distributed under the terms of the GNU GPLv3 license.
"""Trace/profile identity and synthetic, deliberately non-hardware budgets."""

from dataclasses import dataclass
import hashlib
import json
import math
from pathlib import Path

CHANNELS = ("A", "B", "C", "E")
TOWERS = CHANNELS[:3]
SCHEMA = 1
HALF_CLOCK = 1 << 31
CLOCK_MASK = (1 << 32) - 1


class Invalid(ValueError):
    """A deterministic verification failure with a machine-readable reason."""

    def __init__(self, reason, location=""):
        self.reason = reason
        self.location = location
        super().__init__(f"{reason}: {location}" if location else reason)


def finite(x):
    try:
        return type(x) in (int, float) and math.isfinite(x)
    except OverflowError:
        return False


def integer(x, minimum=0):
    return type(x) is int and x >= minimum


def canonical_bytes(value):
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode("utf-8")


def identity(value):
    return hashlib.sha256(canonical_bytes(value)).hexdigest()


def signed_document(document):
    """Return a new document with its canonical payload hash."""
    payload = {k: v for k, v in document.items() if k != "sha256"}
    return {**payload, "sha256": identity(payload)}


def verify_document(document, reason):
    if not isinstance(document, dict):
        raise Invalid(reason)
    try:
        expected = signed_document(document)["sha256"]
    except (ValueError, TypeError, OverflowError) as err:
        raise Invalid(reason) from err
    if document.get("sha256") != expected:
        raise Invalid(reason)


def load_json(path):
    def parse_pairs(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise Invalid("duplicate_json_key", key)
            result[key] = value
        return result

    def invalid_constant(value):
        raise Invalid("non_finite_json", value)

    def parse_float(value):
        number = float(value)
        if not finite(number):
            raise Invalid("non_finite_json", value)
        return number

    with Path(path).open(encoding="utf-8") as stream:
        return json.load(
            stream,
            object_pairs_hook=parse_pairs,
            parse_constant=invalid_constant,
            parse_float=parse_float,
        )


def write_json(path, document):
    with Path(path).open("x", encoding="utf-8") as stream:
        json.dump(document, stream, sort_keys=True, indent=2, allow_nan=False)
        stream.write("\n")


def unwrap_ticks(ticks, start_tick):
    """Resolve uint32 tick residues in one known, bounded half-range epoch."""
    if not integer(start_tick):
        raise Invalid("clock_anchor")
    result = []
    for tick in ticks:
        if not integer(tick) or tick > CLOCK_MASK:
            raise Invalid("clock_word")
        delta = (tick - start_tick) & CLOCK_MASK
        if delta >= HALF_CLOCK:
            raise Invalid("clock_half_range")
        absolute = start_tick + delta
        if result and absolute <= result[-1]:
            raise Invalid("clock_order")
        result.append(absolute)
    return result


@dataclass(frozen=True)
class Budget:
    """Fixture-only timing and trajectory budgets."""

    step_high_ticks: int = 4
    step_low_ticks: int = 4
    dir_hold_ticks: int = 10
    dir_setup_ticks: int = 10
    lead_ticks: int = 6
    max_shift_ticks: int = 120
    native_fit_ticks: int = 2
    max_fit_error_ticks: int = 2
    max_run_growth: float = 3.0
    max_cartesian_mm: float = 0.055
    max_extrusion_mm: float = 0.055
    max_tower_skew_steps: int = 1
    condition_limit: float = 16.0

    def __post_init__(self):
        required_positive = (
            "step_high_ticks",
            "step_low_ticks",
            "lead_ticks",
            "max_shift_ticks",
            "max_tower_skew_steps",
        )
        allowed_zero = (
            "dir_hold_ticks",
            "dir_setup_ticks",
            "native_fit_ticks",
            "max_fit_error_ticks",
        )
        for name in required_positive + allowed_zero:
            if not integer(getattr(self, name), int(name in required_positive)):
                raise Invalid("budget_value", name)
        for name, floor in (
            ("max_run_growth", 1.0),
            ("max_cartesian_mm", 0.0),
            ("max_extrusion_mm", 0.0),
            ("condition_limit", 1.0),
        ):
            n = getattr(self, name)
            if not finite(n) or n < floor:
                raise Invalid("budget_value", name)


def seal_trace(raw):
    """Bind an inert acquisition to its provenance and synthetic phase epoch."""
    payload = dict(raw)
    payload["schema"] = SCHEMA
    payload["transport"] = "none"
    payload["operation"] = "offline_motion"
    # Profiles from one trace must not start up in another trace or epoch.
    payload["phase_epoch"] = identity(
        {
            key: payload.get(key)
            for key in (
                "source_revision",
                "case",
                "start_tick",
                "end_tick",
                "clock_hz",
                "geometry",
                "channels",
            )
        }
    )
    return signed_document(payload)


def fixture_profile(trace, axes=("A",), amplitude=0.045):
    """Create an explicit synthetic profile for a specific trace."""
    channels = {}
    for axis in axes:
        if axis not in TOWERS:
            raise Invalid("profile_channel", axis)
        source = trace["channels"][axis]
        channels[axis] = {
            "motor_id": f"{trace.get('machine_id', 'delta-fixture')}:{axis}",
            "step_mm": source["step_mm"],
            "electrical_steps": 64,
            "direction_convention": 1,
            "origin": {
                "count": source["initial_count"],
                "phase_index": 0,
                "kind": "synthetic-command-index",
            },
            "speed_mm_s": [5.0, 600.0],
            "position_mm": [[-400.0, 400.0]] * 3,
            "harmonics": {
                "positive": [
                    {"order": 4, "amplitude_step": amplitude, "phase_rad": 0.8}
                ],
                "negative": [
                    {"order": 4, "amplitude_step": amplitude, "phase_rad": -0.6}
                ],
            },
        }
    return signed_document(
        {
            "schema": SCHEMA,
            "validity": "synthetic-only",
            "machine_id": trace.get("machine_id", "delta-fixture"),
            "phase_epoch": trace["phase_epoch"],
            "trace_sha256": trace["sha256"],
            "model_version": "mcrib-m2b-1",
            "calibration_version": "fixture-1",
            "provenance": "original synthetic fixture coefficients",
            "units": {
                "amplitude": "command-step",
                "phase": "radian",
                "speed": "mm/s",
                "position": "mm",
            },
            "channels": channels,
        }
    )


def validate_profile(trace, profile):
    verify_document(profile, "profile_checksum")
    if (
        profile.get("schema") != SCHEMA
        or profile.get("validity") != "synthetic-only"
    ):
        raise Invalid("profile_schema_or_validity")
    if profile.get("phase_epoch") != trace["phase_epoch"]:
        raise Invalid("stale_phase_epoch")
    if profile.get("trace_sha256") != trace["sha256"]:
        raise Invalid("profile_trace_identity")
    machine = trace.get("machine_id", "delta-fixture")
    if profile.get("machine_id") != machine:
        raise Invalid("profile_machine_identity")
    if profile.get("units") != {
        "amplitude": "command-step",
        "phase": "radian",
        "speed": "mm/s",
        "position": "mm",
    }:
        raise Invalid("profile_units")
    for name in ("model_version", "calibration_version", "provenance"):
        if not isinstance(profile.get(name), str) or not profile[name].strip():
            raise Invalid("profile_provenance", name)
    channels = profile.get("channels")
    if (
        not isinstance(channels, dict)
        or not channels
        or set(channels) - set(TOWERS)
    ):
        raise Invalid("profile_channel")
    for axis, c in channels.items():
        if not isinstance(c, dict) or c.get("motor_id") != f"{machine}:{axis}":
            raise Invalid("profile_motor_identity", axis)
        if (
            not finite(c.get("step_mm"))
            or c["step_mm"] != trace["channels"][axis]["step_mm"]
        ):
            raise Invalid("profile_step_geometry", axis)
        resolution = c.get("electrical_steps")
        if not integer(resolution, 4) or resolution > 4096:
            raise Invalid("profile_phase_resolution", axis)
        if type(c.get("direction_convention")) is not int or c[
            "direction_convention"
        ] not in (-1, 1):
            raise Invalid("profile_direction", axis)
        ref = c.get("origin")
        if (
            not isinstance(ref, dict)
            or ref.get("kind") != "synthetic-command-index"
            or type(ref.get("count")) is not int
            or not integer(ref.get("phase_index"))
            or ref["phase_index"] >= resolution
        ):
            raise Invalid("profile_phase_origin", axis)
        speeds = c.get("speed_mm_s")
        bounds = c.get("position_mm")
        if not pair(speeds) or not 0 < speeds[0] < speeds[1]:
            raise Invalid("profile_speed_domain", axis)
        if (
            not isinstance(bounds, list)
            or len(bounds) != 3
            or any(not pair(b) or b[0] >= b[1] for b in bounds)
        ):
            raise Invalid("profile_position_domain", axis)
        harmonic = c.get("harmonics")
        if not isinstance(harmonic, dict) or set(harmonic) != {
            "positive",
            "negative",
        }:
            raise Invalid("profile_direction_terms", axis)
        for terms in harmonic.values():
            if not isinstance(terms, list) or len(terms) > resolution // 2:
                raise Invalid("profile_terms", axis)
            seen = set()
            for term in terms:
                if (
                    not isinstance(term, dict)
                    or not integer(term.get("order"), 1)
                    or term["order"] * 2 >= resolution
                    or not finite(term.get("amplitude_step"))
                    or not 0 <= term["amplitude_step"] <= 4
                    or not finite(term.get("phase_rad"))
                ):
                    raise Invalid("profile_harmonic", axis)
                if term["order"] in seen:
                    raise Invalid("profile_duplicate_order", axis)
                seen.add(term["order"])
    return channels


def pair(values):
    return (
        isinstance(values, (list, tuple))
        and len(values) == 2
        and all(finite(x) for x in values)
    )
