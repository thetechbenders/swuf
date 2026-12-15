#!/usr/bin/env python3
# This file may be distributed under the terms of the GNU GPLv3 license.
"""Offline two-zone thermal fit, replay and policy comparisons."""
import argparse
import csv
from dataclasses import asdict, dataclass, replace
import hashlib
import itertools
import json
import math
from pathlib import Path

from klippy.extras.thermal_assist_core import (
    Decision, PolicyDecision, Snapshot, State, Supervisor, Zone,
)

# Test harness settings only. No Klipper config or boilerplate output.
STEP = 1.
DURATION = 1800
TARGET = 60.
AUXILIARY_FRACTION = .65
SETTLE_BAND = .5


@dataclass(frozen=True)
class Capture:
    label: str
    sha256: str
    rows: tuple


def read_capture(path, label):
    """Project one contiguous native-time capture into six numeric channels."""
    digest = hashlib.sha256()
    names, state, rows = None, {}, []
    with path.open('rb') as source:
        for line in source:
            digest.update(line)
            frame = json.loads(line)
            if 'heater_objects' in frame:
                names = [frame['heater_objects'][role] for role in ('inner', 'outer')]
            if frame['type'] != 'sample':
                continue
            if frame.get('valid') is not True or names is None:
                raise ValueError('Invalid telemetry frame or missing heater roles')
            for name in names:
                if name in frame['status']:
                    state.setdefault(name, {}).update(frame['status'][name])
            stamp = frame['printer_eventtime_s']
            if not math.isfinite(stamp):
                raise ValueError('Invalid telemetry clock')
            zones = [state[name] for name in names]
            values = [z[field] for field in ('temperature', 'power', 'target')
                      for z in zones]
            if (not all(math.isfinite(x) for x in values)
                    or not all(0. <= x <= 1. for x in values[2:4])
                    or min(values[4:]) < 0.):
                raise ValueError('Invalid telemetry temperatures, duty or targets')
            if rows and (stamp < rows[-1][0] or stamp - rows[-1][0] > 2.):
                raise ValueError('Reordered telemetry or gap larger than 2 seconds')
            if rows and stamp == rows[-1][0]:
                # Keep the latest revision at this instant. A zero-width
                # interval contributes no weight to the fit.
                rows[-1] = (stamp, *values)
            else:
                rows.append((stamp, *values))
    if len(rows) < 2:
        raise ValueError('Insufficient telemetry')
    origin = rows[0][0]
    return Capture(label, digest.hexdigest(), tuple(
        (stamp - origin, *values) for stamp, *values in rows))


def grid(capture):
    """One-second grid, interpolated temperatures and time-averaged held PWM."""
    import numpy as np

    raw = np.asarray(capture.rows)
    time, temperature, duty = raw[:, 0], raw[:, 1:3], raw[:, 3:5]
    ticks = np.arange(0, int(time[-1]) + 1, STEP)
    temperatures = np.column_stack([np.interp(ticks, time, column)
                                    for column in temperature.T])
    duty_area = np.vstack((np.zeros(2), np.cumsum(
        duty[:-1] * np.diff(time)[:, None], axis=0)))
    area_ticks = np.column_stack([np.interp(ticks, time, column)
                                  for column in duty_area.T])
    return temperatures, np.diff(area_ticks, axis=0) / STEP


@dataclass(frozen=True)
class Node:
    gain: float
    transfer: float
    linear_loss: float
    quadratic_loss: float

    def rate(self, temperature, neighbor, filtered_duty, ambient):
        excess = temperature - ambient
        return (self.gain * filtered_duty + self.transfer * (neighbor - temperature)
                - self.linear_loss * excess
                - self.quadratic_loss * excess * abs(excess) / 40.)


@dataclass(frozen=True)
class Plant:
    primary: Node
    auxiliary: Node
    ambient: float
    lag: float

    def step(self, temperatures, filtered, command):
        """One step with exact first-order command lag and Euler temperatures."""
        lagged, loading = lag_step(filtered, command, self.lag)
        p, a = temperatures
        tp = p + STEP * self.primary.rate(p, a, loading[0], self.ambient)
        ta = a + STEP * self.auxiliary.rate(a, p, loading[1], self.ambient)
        return (tp, ta), lagged


def lag_step(previous, command, lag):
    if not lag:
        return command, command
    decay = math.exp(-STEP / lag)
    mean_weight = -math.expm1(-STEP / lag) * lag / STEP
    return (tuple(u + (old - u) * decay for old, u in zip(previous, command)),
            tuple(u + (old - u) * mean_weight for old, u in zip(previous, command)))


def windows(temperatures, duty, ambient, lag, length):
    import numpy as np

    filtered = np.zeros_like(duty)
    state = tuple(duty[0])
    for i, demand in enumerate(duty):
        state, filtered[i] = lag_step(state, demand, lag)
    mid = (temperatures[:-1] + temperatures[1:]) / 2
    excess = mid - ambient
    count = len(duty) // length * length
    # Terms integrate over disjoint windows to avoid fitting a derivative
    # of quantized telemetry. A separate design for each heat-balance equation.
    features = [np.column_stack((
        filtered[:, n], mid[:, 1-n] - mid[:, n], -excess[:, n],
        -excess[:, n] * np.abs(excess[:, n]) / 40.,
    ))[:count].reshape((-1, length, 4)).mean(axis=1) for n in range(2)]
    observed = (temperatures[length:count+1:length] - temperatures[:count:length])
    return features, observed / (length * STEP)


def fit_nonnegative(features, observed):
    """Find the best nonnegative least-squares face for four coefficients."""
    import numpy as np

    norms = np.linalg.norm(features, axis=0)
    scale = np.where(norms > 0, norms, 1.)
    normalized = features / scale
    best = np.zeros(4)
    best_error = np.linalg.norm(observed)
    for size in range(1, 5):
        for face in itertools.combinations(range(4), size):
            values, *_ = np.linalg.lstsq(normalized[:, face], observed, rcond=None)
            if min(values) < -1e-10:
                continue
            error = np.linalg.norm(normalized[:, face] @ values - observed)
            if error < best_error:
                best_error = error
                best.fill(0.)
                best[list(face)] = np.maximum(values, 0.)
    condition = float(np.linalg.cond(normalized))
    return Node(*(float(value) for value in best / scale)), {
        'rank': int(np.linalg.matrix_rank(normalized)),
        'condition': condition if math.isfinite(condition) else None,
        'window_rmse_c_per_s': float(best_error / math.sqrt(len(observed))),
    }


def replay(plant, temperatures, duty):
    import numpy as np

    output = [tuple(temperatures[0])]
    filtered = tuple(duty[0])
    for command in duty:
        temp, filtered = plant.step(output[-1], filtered, command)
        output.append(temp)
    difference = np.asarray(output) - temperatures
    return {
        'rmse_c': np.sqrt(np.mean(difference ** 2, axis=0)).tolist(),
        'mean_error_c': difference.mean(axis=0).tolist(),
        'final_error_c': difference[-1].tolist(),
    }


def fit(grids, ambient, lag, length):
    import numpy as np

    designs = [windows(*data, ambient, lag, length) for data in grids.values()]
    nodes, diagnostics = [], []
    for i in range(2):
        features = np.vstack([design[0][i] for design in designs])
        observed = np.concatenate([design[1][:, i] for design in designs])
        node, diagnostic = fit_nonnegative(features, observed)
        nodes.append(node)
        diagnostics.append(diagnostic)
    plant = Plant(*nodes, ambient, lag)
    errors = {label: replay(plant, *data) for label, data in grids.items()}
    # Equal weight per experiment at scoring time. The fit itself weights
    # each complete fixed-length integration window equally.
    score = sum(sum(error['rmse_c']) for error in errors.values()) / (2 * len(errors))
    return plant, dict(ambient=ambient, lag=lag, window=length, score=score,
                       diagnostics=diagnostics, replay=errors, plant=asdict(plant))


class Threshold:
    name = 'threshold'

    def evaluate(self, snapshot):
        zone = snapshot.primary
        if zone.temperature >= zone.target - 2.:
            return PolicyDecision(Decision.HANDOFF, 'fixed_temperature_margin')
        return Decision.ASSIST


class RateAware:
    name = 'rate_aware'

    def evaluate(self, snapshot):
        zone = snapshot.primary
        rise = max(0., zone.rate or 0.) * 18.
        if zone.temperature + rise >= zone.target - 2.:
            return PolicyDecision(Decision.HANDOFF, 'rate_projected_temperature')
        return Decision.ASSIST


def regulator(temperature, target, integral):
    """Fixture PI, shared by all scenarios. No production PID parameters."""
    error = target - temperature
    proposed = integral + .0007 * error * STEP
    raw = .135 * error + proposed
    if 0. <= raw <= 1. or (raw > 1. and error < 0) or (raw < 0. and error > 0):
        integral = proposed
    return max(0., min(1., .135 * error + integral)), integral


class Predictive:
    name = 'predictive'

    def __init__(self, plant):
        self.plant = plant
        self.filtered = (0., 0.)
        self.integral = 0.

    def evaluate(self, snapshot):
        temperatures = (snapshot.primary.temperature, snapshot.auxiliary.temperature)
        target = snapshot.primary.target
        filtered, integral = self.filtered, self.integral
        peak = temperatures[0]
        for _ in range(54):
            u, integral = regulator(temperatures[0], target, integral)
            temperatures, filtered = self.plant.step(temperatures, filtered, (u, 0.))
            peak = max(peak, temperatures[0])
        if peak >= target - .65:
            return PolicyDecision(Decision.HANDOFF, 'predicted_primary_peak_after_cut')
        return Decision.ASSIST


def simulate(plant, start, policy):
    supervisor = Supervisor('primary', 'auxiliary', enabled=True,
                            policy=policy, max_sample_age=STEP)
    if policy:
        supervisor.request(TARGET, 1, 0, 0.)
    temperatures, filtered, integral, rate = start, (0., 0.), 0., 0.
    trace = []
    previous_state = None
    for index in range(DURATION + 1):
        now = index * STEP
        if isinstance(policy, Predictive):
            # Command lag is propagated from simulated inputs and the nominal
            # predictor. The predictor never sees the actual fitted variant.
            policy.integral = integral
        frame = Snapshot(Zone(temperatures[0], now, TARGET, 1, rate=rate),
                         Zone(temperatures[1], now, 0., 0),
                         coupling=plant.primary.transfer,
                         residual_energy=max(0., temperatures[1] - temperatures[0]))
        supervisor.observe(frame, now)
        status = supervisor.get_status()
        if supervisor.state is State.FAULT:
            raise ValueError('Inert policy fault: ' + status['termination_reason'])
        primary, integral = regulator(temperatures[0], TARGET, integral)
        auxiliary = AUXILIARY_FRACTION if status['simulated_auxiliary_owned'] else 0.
        rationale = ''
        if status['state'] != previous_state:
            rationale = status['handoff_rationale'] or ''
        trace.append((now, *temperatures, primary, auxiliary,
                      status['state'], rationale))
        previous_state = status['state']
        next_temperatures, filtered = plant.step(temperatures, filtered, (primary, auxiliary))
        if isinstance(policy, Predictive):
            policy.filtered, _ = lag_step(policy.filtered, (primary, auxiliary),
                                          policy.plant.lag)
        rate = (next_temperatures[0] - temperatures[0]) / STEP
        temperatures = next_temperatures
    return trace


def metrics(trace):
    handoff = next((i for i, row in enumerate(trace) if row[5] == 'HANDOFF'), None)
    primary = [row[1] for row in trace]
    unsettled = [i for i, temperature in enumerate(primary)
                 if abs(temperature - TARGET) > SETTLE_BAND]
    settle = unsettled[-1] + 1 if unsettled else 0
    peak = max(primary)
    return {
        'first_target_s': next((row[0] for row in trace if row[1] >= TARGET), None),
        'peak_c': peak,
        'overshoot_c': max(0., peak - TARGET),
        'settle_s': trace[settle][0] if settle < len(trace) and trace[-1][0] - trace[settle][0] >= 120. else None,
        'assist_s': sum(row[4] > 0 for row in trace[:-1]) * STEP,
        'handoff_s': trace[handoff][0] if handoff is not None else None,
        'rise_120s_after_handoff_c': (
            max(primary[handoff:handoff + 121]) - primary[handoff]
            if handoff is not None else None),
        'primary_demand_fraction_s': sum(row[3] for row in trace[:-1]) * STEP,
        'auxiliary_demand_fraction_s': sum(row[4] for row in trace[:-1]) * STEP,
    }


def characterize(paths, output):
    captures = [read_capture(path, label) for label, path in paths]
    grids = {capture.label: grid(capture) for capture in captures}
    variants = [fit(grids, ambient, lag, length)
                for ambient, lag, length in itertools.product(
                    (22., 25., 28.), (0., 8., 20.), (12, 24))]
    nominal, best = min(variants, key=lambda fit_result: fit_result[1]['score'])
    weak, strong = [
        replace(nominal, primary=replace(nominal.primary, transfer=nominal.primary.transfer * factor),
                auxiliary=replace(nominal.auxiliary, transfer=nominal.auxiliary.transfer * factor))
        for factor in (.35, 2.)]
    plants = [('fit-%02d' % index, plant) for index, (plant, _) in enumerate(variants)]
    plants += [('weak_transfer', weak), ('strong_transfer', strong)]
    # Record the actual observed initial thermal conditions at first demand,
    # plus a fixture-only hotter auxiliary as a residual-heat stress case.
    starts = {}
    for capture in captures:
        row = next(row for row in capture.rows if row[5] > 0.)
        starts[capture.label] = row[1:3]
    starts['synthetic_warm_auxiliary'] = (30., 47.)

    records = []
    output.mkdir(parents=True, exist_ok=True)
    with (output / 'policy-traces.csv').open('w', newline='') as tracefile:
        traces = csv.writer(tracefile, lineterminator='\n')
        traces.writerow(('scenario', 'start', 'policy', 'time_s', 'primary_c',
                         'auxiliary_c', 'primary_duty', 'auxiliary_duty', 'state',
                         'handoff_rationale'))
        for (scenario, plant), (label, start) in itertools.product(plants, starts.items()):
            for policy in (None, Threshold(), RateAware(), Predictive(nominal)):
                name = policy.name if policy else 'primary_only'
                trace = simulate(plant, start, policy)
                records.append(dict(scenario=scenario, start=label, policy=name,
                                    **metrics(trace)))
                if plant is nominal or scenario in ('weak_transfer', 'strong_transfer'):
                    for now, p, a, up, ua, state, rationale in trace:
                        traces.writerow((scenario, label, name, now, f'{p:.6f}',
                                         f'{a:.6f}', f'{up:.6f}', f'{ua:.6f}', state, rationale))
    source_records = [
        dict(label=c.label, sha256=c.sha256, native_rows=len(c.rows),
             elapsed_s=c.rows[-1][0], capture_initial_c=c.rows[0][1:3],
             heat_start_c=starts[c.label]) for c in captures]
    with (output / 'thermal-model.json').open('w') as summary:
        json.dump(dict(captures=source_records, best=best,
                       best_scenario=next(label for label, p in plants if p is nominal),
                       profiles=[result for _, result in variants],
                       metrics=records), summary, indent=2, allow_nan=False)
        summary.write('\n')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--inner-only', required=True, type=Path)
    parser.add_argument('--combined', required=True, type=Path)
    parser.add_argument('--verified-90c', type=Path,
                        help='Include only with a completed, verified evidence package')
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    paths = [('inner_60', args.inner_only), ('combined_60', args.combined)]
    if args.verified_90c:
        paths.append(('inner_90', args.verified_90c))
    characterize(paths, args.output)


if __name__ == '__main__':
    main()
