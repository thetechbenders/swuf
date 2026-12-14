# SPDX-License-Identifier: GPL-3.0-only
"""Non-actuating command/receiver sensitivity analysis for McRib M2-B.

The phasor experiment retains the independently written M1-B model and
assumptions. It works directly in the frequency domain. Schedule projections
and separate held-valid STEP-count paths extend that original study.
"""

import cmath
from fractions import Fraction
import math
from pathlib import Path
from html import escape


M1_B_SOURCE = (
    "https://drive.google.com/file/d/1g9nsA1hEUWJX8JNx-ySqsGEl8q7y306L/view"
)
S1_REFERENCE = (
    "https://github.com/danielbrownjr/project-reflex/blob/"
    "db2faee3fe91b35babb07aa3ddf9fc47fe55018c/"
    "docs/research/m3-control-law.md#L25"
)
ORDER_HZ = (22, 35, 60, 95, 140, 220)
STRUCTURE_HZ = 40
MOTOR_DISTURBANCE_UM = 2.0
STRUCTURE_DISTURBANCE_UM = 8.0
MODELS = {
    "ideal_open_loop": None,
    "low_bandwidth": (18.0, 0.9, 0.001, 30.0),
    "high_bandwidth_damped": (150.0, 0.8, 0.0002, 190.0),
    "high_bandwidth_delayed": (95.0, 0.35, 0.002, 80.0),
}
ASSUMED_RATES = (6669.6, 13339.25, 20008.9)
SAMPLE_PHASES = (0.0, 0.25, 0.5, 0.75)
MAX_SNAPSHOTS = 250_000
VARIANTS = {
    "nominal": (False, False),
    "phase_timing": (True, False),
    "input_shaping": (False, True),
    "combined": (True, True),
}


def reference_transfer(frequency, model):
    """Assumed reference-to-command-response transfer with a pure delay."""
    if model is None:
        return 1 + 0j
    natural_hz, damping, delay_s, filter_hz = model
    ratio = frequency / natural_hz
    lag = cmath.exp(-2j * math.pi * frequency * delay_s)
    return lag / (
        (1 - ratio * ratio + 2j * damping * ratio)
        * (1 + 1j * frequency / filter_hz)
    )


def _motor_outcome(ratio):
    if math.isclose(ratio, 1.0, abs_tol=1e-12, rel_tol=0):
        return "unchanged"
    return "improvement" if ratio < 1 else "amplification"


def _spectral_rows():
    """Evaluate two independent tones and coherent motor-order cancellation."""
    baseroot = math.hypot(MOTOR_DISTURBANCE_UM, STRUCTURE_DISTURBANCE_UM)
    # Undamped ZV at the structural frequency. The two equal taps exactly
    # cancel at the notch. Neither the motor disturbance nor its correction is
    # part of this separate structural excitation.
    rows = []
    for name, model in MODELS.items():
        for hz in ORDER_HZ:
            h = reference_transfer(hz, model)
            for variant, (corrected, shaped) in VARIANTS.items():
                motor_ratio = abs(1 - h) if corrected else 1.0
                motor_um = MOTOR_DISTURBANCE_UM * motor_ratio
                structure_um = 0.0 if shaped else STRUCTURE_DISTURBANCE_UM
                combined_amplitude = math.hypot(motor_um, structure_um)
                rms_ratio = combined_amplitude / baseroot
                outcome = _motor_outcome(motor_ratio)
                rows.append(
                    {
                        "model": name,
                        "motor_order_hz": hz,
                        "variant": variant,
                        "receiver_gain": abs(h),
                        "receiver_phase_deg": math.degrees(cmath.phase(h)),
                        "motor_order_amplitude_um": motor_um,
                        "motor_ratio_to_matching_no_retiming": motor_ratio,
                        "motor_outcome": outcome,
                        "structural_amplitude_40_hz_um": structure_um,
                        "global_rms_um": combined_amplitude / math.sqrt(2),
                        "global_rms_ratio_to_nominal": rms_ratio,
                        "global_rms_improved_with_motor_amplification": (
                            rms_ratio < 1 and outcome == "amplification"
                        ),
                        "following_error_of_correction_um": (
                            motor_um if corrected else 0.0
                        ),
                    }
                )
    return rows


def _delay_sensitivity():
    response = []
    for delay_s in (0.0, 0.0005, 0.001, 0.002, 0.004, 0.008):
        nominal = MODELS["high_bandwidth_delayed"]
        model = nominal[:2] + (delay_s, nominal[3])
        for hz in ORDER_HZ:
            h = reference_transfer(hz, model)
            ratio = abs(1 - h)
            response.append(
                {
                    "pure_reference_delay_s": delay_s,
                    "motor_order_hz": hz,
                    "receiver_phase_deg": math.degrees(cmath.phase(h)),
                    "motor_residual_ratio": ratio,
                    "motor_outcome": _motor_outcome(ratio),
                }
            )

    # A separate hypothetical feedback example, distinct from the pure delay
    # in the transfer function. For x[k+1] = x[k] - g*x[k-d], roots satisfy
    # z**d * (z - 1) + g = 0. The first unit-circle crossing for positive g
    # is at theta = pi/(2*d+1), hence g_crit = 2*sin(theta/2).
    feedback = []
    for d in (0, 1, 2, 4, 8):
        boundary = 2 * math.sin(math.pi / (4 * d + 2))
        for gain in (0.15, 0.5, 0.9):
            feedback.append(
                {
                    "delay_samples": d,
                    "gain": gain,
                    "first_unit_circle_crossing_gain": boundary,
                    "model_asymptotically_stable": 0 < gain < boundary,
                }
            )
    return response, feedback


class CountVelocityEstimator:
    """S1-reference-derived feed-forward state in command counts/sample."""

    def __init__(self):
        self.held_delta = 0
        self.filtered_delta = 0.0

    def update(self, raw_delta):
        accepted = -20 < raw_delta < 20
        if accepted:
            self.held_delta = raw_delta
        self.filtered_delta = (
            0.99 * self.filtered_delta + 0.01 * self.held_delta
        )
        return self.filtered_delta, accepted


def _edges(sequence):
    """Validate ascending unwrapped integer ticks and signed directions."""
    validated = []
    for tick, direction in sequence:
        if (
            type(tick) is not int
            or type(direction) is not int
            or direction not in (-1, 1)
        ):
            raise ValueError("Receiver edges require integer ticks and ±1 sign")
        if validated and tick <= validated[-1][0]:
            raise ValueError("Receiver ticks must be ascending and unwrapped")
        validated.append((tick, direction))
    return validated


def _snapshots(edges, start, end, interval, phase):
    # Use a rational phase/period so the at-snapshot tie rule is stable even for
    # ticks past a 32-bit rollover or larger than a float's integer precision.
    # Fraction is only used to construct an integer recurrence, not per sample.
    initial = start + interval * phase
    denom = (
        initial.denominator
        * interval.denominator
        // math.gcd(initial.denominator, interval.denominator)
    )
    origin = (initial * denom).numerator
    stride = (interval * denom).numerator
    pos, count = 0, 0
    for when in range(origin, end * denom + 1, stride):
        while pos < len(edges) and edges[pos][0] * denom <= when:
            count += edges[pos][1]
            pos += 1
        yield count


def _snapshot_comparison(
    stock, candidate, clock_hz, start, end, rate_hz, phase
):
    interval = Fraction(clock_hz) / Fraction(str(rate_hz))
    phase_fraction = Fraction(str(phase))
    if (end - start) / interval + 1 > MAX_SNAPSHOTS:
        raise ValueError("Receiver horizon exceeds the offline snapshot budget")
    first = _snapshots(stock, start, end, interval, phase_fraction)
    second = _snapshots(candidate, start, end, interval, phase_fraction)
    old_count = next(first, 0)
    new_count = next(second, 0)
    peak_command_difference = abs(new_count - old_count)
    old_filter, new_filter = CountVelocityEstimator(), CountVelocityEstimator()
    samples = changed = old_outliers = new_outliers = raw_peak = 0
    filtered_peak = sum_squared = 0.0
    for old_next, new_next in zip(first, second):
        old_delta, new_delta = old_next - old_count, new_next - new_count
        a, old_accepted = old_filter.update(old_delta)
        b, new_accepted = new_filter.update(new_delta)
        diff = b - a
        changed += old_delta != new_delta
        samples += 1
        old_outliers += not old_accepted
        new_outliers += not new_accepted
        raw_peak = max(raw_peak, abs(new_delta - old_delta))
        peak_command_difference = max(
            peak_command_difference, abs(new_next - old_next)
        )
        filtered_peak = max(filtered_peak, abs(diff))
        sum_squared += diff * diff
        old_count, new_count = old_next, new_next
    return {
        "assumed_sample_rate_hz": rate_hz,
        "clock_phase_periods": phase,
        "velocity_intervals": samples,
        "changed_delta_intervals": changed,
        "changed_fraction": changed / samples if samples else None,
        "stock_held_invalid_raw_delta_samples": old_outliers,
        "candidate_held_invalid_raw_delta_samples": new_outliers,
        "peak_absolute_count_difference_steps": peak_command_difference,
        "peak_raw_delta_difference_steps_per_sample": raw_peak,
        "peak_filtered_difference_steps_per_sample": filtered_peak,
        "rms_filtered_difference_steps_per_sample": (
            math.sqrt(sum_squared / samples) if samples else None
        ),
    }


def _count_projections(stock, candidate, clock_hz, start, end):
    """Project piecewise-constant count difference on fixed wall-time tones.

    This is command excitation from the supplied schedules. It has no measured
    rotor phase, fitted vibration or estimate of installed receiver response.
    """
    changes = {}
    for sign, sequence in ((-1, stock), (1, candidate)):
        for tick, direction in sequence:
            changes[tick] = changes.get(tick, 0) + sign * direction
    changes = [
        (tick, delta) for tick, delta in sorted(changes.items()) if delta
    ]
    duration = (end - start) / clock_hz
    intervals = []
    count = 0
    for i, (tick, delta) in enumerate(changes):
        count += delta
        next_tick = changes[i + 1][0] if i + 1 < len(changes) else end
        if count and next_tick > tick:
            a = (tick - start) / clock_hz
            b = (next_tick - start) / clock_hz
            intervals.append((a, b, count))
    rows = []
    for hz in ORDER_HZ:
        omega = 2 * math.pi * hz
        total = sum(
            count
            * (cmath.exp(-1j * omega * a) - cmath.exp(-1j * omega * b))
            / (1j * omega)
            for a, b, count in intervals
        )
        phasor = 2 * total / duration
        rows.append(
            {
                "frequency_hz": hz,
                "complex_projection_steps": [phasor.real, phasor.imag],
                "projection_magnitude_steps": abs(phasor),
                "assumed_output_magnitudes_steps": {
                    name: abs(phasor * reference_transfer(hz, model))
                    for name, model in MODELS.items()
                },
            }
        )
    return rows


def receiver_study(channels=None, *, clock_hz=None, horizon_ticks=None):
    """Return JSON-safe synthetic results and optional schedule comparisons.

    Channels map a name to {'stock': [(tick, direction), ...], 'candidate':
    [(tick, direction), ...]}. Ticks share an unwrapped integer reference.
    An optional inclusive (start, end) tick window overrides uniform padding
    about the first/last events across all observed channels.
    """
    spectral = _spectral_rows()
    pure_delay, feedback_delay = _delay_sensitivity()
    study = {
        "scope": "synthetic receiver sensitivity analysis",
        "provenance": {
            "independent_m1_b_model": M1_B_SOURCE,
            "s1_reference_count_filter": S1_REFERENCE,
        },
        "spectral_assumptions": {
            "motor_disturbance_peak_um": MOTOR_DISTURBANCE_UM,
            "structural_frequency_hz": STRUCTURE_HZ,
            "structural_disturbance_peak_um": STRUCTURE_DISTURBANCE_UM,
            "periodic_rms_assumption": "orthogonal tones over whole periods",
            "reference_model_parameters": [
                "natural_frequency_hz",
                "damping",
                "pure_delay_s",
                "input_filter_corner_hz",
            ],
            "reference_models": MODELS,
            "correction": "fixed phase-opposed profile for ideal unit tracking",
            "structural_shaping": "illustrative undamped two-tap ZV at 40 Hz",
        },
        "spectral_rows": spectral,
        "improvement_cases": [
            row for row in spectral if row["motor_outcome"] == "improvement"
        ],
        "amplification_cases": [
            row for row in spectral if row["motor_outcome"] == "amplification"
        ],
        "pure_delay_sensitivity": pure_delay,
        "hypothetical_feedback_delay_sensitivity": feedback_delay,
        "count_snapshot_assumptions": {
            "assumed_sample_clocks_hz": ASSUMED_RATES,
            "clock_phases_periods": SAMPLE_PHASES,
            "assumed_raw_delta_acceptance": "-20 < signed delta < 20",
            "invalid_delta_policy": "retain previous accepted delta",
            "filter": {"previous": 0.99, "new_held_valid_delta": 0.01},
            "initial_velocity_state": "zero until first count differencing",
            "edge_snapshot_tie_rule": "include edges at the snapshot timestamp",
            "window_policy": "explicit bounds or one slowest period of padding",
            "projections": "finite-window wall-time command offset",
        },
        "schedule_comparisons": {},
    }
    if not channels:
        return study
    if type(clock_hz) is not int or clock_hz <= 0:
        raise ValueError("Receiver clock rate must be a positive integer")
    streams = {
        name: (_edges(raw["stock"]), _edges(raw["candidate"]))
        for name, raw in channels.items()
    }
    all_bounds = [
        (seq[0][0], seq[-1][0])
        for pair in streams.values()
        for seq in pair
        if seq
    ]
    if not all_bounds and horizon_ticks is None:
        return study
    if horizon_ticks is None:
        pad = math.ceil(clock_hz / min(ASSUMED_RATES))
        start = min(a for a, _ in all_bounds) - pad
        end = max(b for _, b in all_bounds) + pad
    else:
        start, end = horizon_ticks
    if (
        type(start) is not int
        or type(end) is not int
        or end <= start
        or any(a < start or b > end for a, b in all_bounds)
    ):
        raise ValueError("Receiver horizon must contain all edges")
    study["schedule_clock_hz"] = clock_hz
    study["schedule_horizon_ticks"] = [start, end]
    for name, (stock, candidate) in streams.items():
        study["schedule_comparisons"][name] = {
            "stock_edge_count": len(stock),
            "candidate_edge_count": len(candidate),
            "terminal_command_difference_steps": (
                sum(d for _, d in candidate) - sum(d for _, d in stock)
            ),
            "count_snapshot_sweep": [
                _snapshot_comparison(
                    stock, candidate, clock_hz, start, end, rate, phase
                )
                for rate in ASSUMED_RATES
                for phase in SAMPLE_PHASES
            ],
            "fixed_frequency_count_offset_projections": _count_projections(
                stock, candidate, clock_hz, start, end
            ),
        }
    return study


def write_comparison_plot(results, path):
    """Save an offline SVG comparing preserved improvement and regressions."""
    rows = results["spectral_rows"]
    scale_max = max(
        2.0, max(r["motor_ratio_to_matching_no_retiming"] for r in rows)
    )
    palette = ("#365069", "#446da8", "#00816c", "#c04c27")
    names = (
        "Ideal open loop",
        "Low bandwidth",
        "High bandwidth, damped",
        "High bandwidth, delayed",
    )
    output = [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1260 820"'
        ' width="1260" height="820">',
        '<rect width="1260" height="820" fill="#ffffff"/>',
        '<g font-family="DejaVu Sans, sans-serif" fill="#263e56">',
    ]

    def label(x, y, value, size, anchor="start"):
        output.append(
            f'<text x="{x}" y="{y}" font-size="{size}" '
            f'text-anchor="{anchor}">{escape(value)}</text>'
        )

    def line(x0, y0, x1, y1, color, width=1):
        length = math.hypot(x1 - x0, y1 - y0)
        if not length:
            return
        factor = width / (2 * length)
        dx, dy = (y1 - y0) * factor, (x0 - x1) * factor
        corners = (
            (x0 + dx, y0 + dy),
            (x1 + dx, y1 + dy),
            (x1 - dx, y1 - dy),
            (x0 - dx, y0 - dy),
        )
        points = " ".join(f"{a:.2f},{b:.2f}" for a, b in corners)
        output.append(f'<polygon points="{points}" fill="{color}"/>')

    x0, x1, y0, y1 = 106, 1190, 190, 456

    def x(hz):
        return x0 + (x1 - x0) * math.log(hz / 20) / math.log(12)

    def y(ratio):
        return y1 - (y1 - y0) * ratio / scale_max

    label(45, 56, "McRib M2-B — Receiver uncertainty", 33)
    label(45, 95, "Motor-order response from assumed transfer functions", 22)
    label(
        45,
        124,
        "Offline parameter sweep with no fitted Shockwave receiver values",
        17,
    )
    output.append(
        '<rect x="106" y="190" width="1084" height="266" fill="#f5f8fb"/>'
    )
    for ratio in (0, 0.5, 1.0, 1.5, 2.0):
        if ratio == 1:
            for left in range(x0, x1, 12):
                line(left, y(ratio), min(left + 6, x1), y(ratio), "#7d8c9b", 2)
        else:
            line(x0, y(ratio), x1, y(ratio), "#d6e1ea")
        label(x0 - 11, y(ratio) + 5, f"{ratio:.1f}×", 15, "end")
    for frequency in ORDER_HZ:
        line(x(frequency), y0, x(frequency), y1, "#d6e1ea")
        label(x(frequency), y1 + 24, str(frequency), 15, "middle")
    for i, (model, color, name) in enumerate(zip(MODELS, palette, names)):
        legend_x = x0 + i * 271
        line(legend_x, 152, legend_x + 30, 152, color, 4)
        label(legend_x + 40, 158, name, 15)
        points = [
            (
                x(row["motor_order_hz"]),
                y(row["motor_ratio_to_matching_no_retiming"]),
            )
            for row in rows
            if row["variant"] == "phase_timing" and row["model"] == model
        ]
        for (a, b), (c, d) in zip(points, points[1:]):
            line(a, b, c, d, color, 3)
        for a, b in points:
            output.append(
                f'<circle cx="{a:.2f}" cy="{b:.2f}" r="5" fill="{color}"/>'
            )
    label(
        (x0 + x1) / 2,
        508,
        "Motor-order frequency (Hz, log scale)",
        18,
        "middle",
    )

    label(
        45,
        564,
        "95 Hz delayed servo — Global RMS can hide motor amplification",
        22,
    )
    example = [
        r
        for r in rows
        if r["model"] == "high_bandwidth_delayed" and r["motor_order_hz"] == 95
    ]
    label(400, 600, "Motor-order peak", 15)
    label(830, 600, "Global RMS", 15)
    for i, row in enumerate(example):
        top = 613 + 42 * i
        label(45, top + 15, row["variant"].replace("_", " ").title(), 16)
        for key, left, color in (
            ("motor_order_amplitude_um", 400, "#c04c27"),
            ("global_rms_um", 830, "#446da8"),
        ):
            value = row[key]
            width = 40 * value
            output.append(
                f'<rect x="{left}" y="{top}" width="{width:.2f}" '
                f'height="19" fill="{color}"/>'
            )
            label(left + width + 8, top + 15, f"{value:.2f} µm", 15)
    label(
        45, 809, "Dashed line marks the no-retiming motor-order amplitude.", 15
    )
    output.extend(("</g>", "</svg>"))
    Path(path).write_text("\n".join(output) + "\n", encoding="utf-8")
