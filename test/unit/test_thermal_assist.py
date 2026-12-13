# Offline lifecycle, Klipper adapter and synthetic two-zone plant tests.
#
# This file may be distributed under the terms of the GNU GPLv3 license.
from dataclasses import replace
import json
import unittest

from klippy.extras import thermal_assist
from klippy.extras.thermal_assist_core import (
    Decision, Snapshot, State, Supervisor, Zone,
)


class ThresholdPolicy:
    name = 'synthetic_threshold'

    def evaluate(self, snapshot):
        if snapshot.primary.temperature >= snapshot.primary.target - 1:
            return Decision.HANDOFF
        return Decision.ASSIST


class RatePolicy:
    name = 'synthetic_rate'

    def evaluate(self, snapshot):
        primary = snapshot.primary
        if primary.temperature + 4 * primary.rate >= primary.target - 1:
            return Decision.HANDOFF
        return Decision.ASSIST


def supervisor(policy=None):
    return Supervisor('alpha', 'beta', enabled=True,
                      policy=policy or ThresholdPolicy(), max_sample_age=2.)


def snapshot(now, temperature=25., auxiliary_target=0.):
    return Snapshot(Zone(temperature, now, 60., 17),
                    Zone(24., now, auxiliary_target, 8))


class SupervisorTest(unittest.TestCase):
    def enter(self, desired):
        instance = supervisor()
        instance.request(60., 17, 8, 1.)
        if desired is not State.PREFLIGHT:
            instance.observe(snapshot(2.), 2.)
        if desired in (State.HANDOFF, State.PRIMARY_ONLY):
            instance.observe(snapshot(3., 59.), 3.)
        if desired is State.PRIMARY_ONLY:
            instance.observe(snapshot(4., 58.), 4.)
        self.assertIs(instance.state, desired)
        return instance

    def test_default_disabled_and_no_policy_admission(self):
        for instance, state in ((Supervisor(), State.DISABLED),
                                (Supervisor('a', 'b', enabled=True), State.IDLE)):
            with self.assertRaises(ValueError):
                instance.request(60., 17, 8, 1.)
            instance.observe(snapshot(2.), 2.)
            self.assertIs(instance.state, state)
            self.assertFalse(instance.get_status()['simulated_auxiliary_owned'])

    def test_config_validation(self):
        for primary, auxiliary in ((None, 'b'), ('a', None), ('a', 'a'),
                                   (' a', 'b'), ('a b', 'c'), ('a', '')):
            with self.subTest(primary=primary, auxiliary=auxiliary):
                with self.assertRaises(ValueError):
                    Supervisor(primary, auxiliary, enabled=True)
        for age in (None, 0, -1, float('nan'), float('inf')):
            with self.subTest(age=age), self.assertRaises(ValueError):
                Supervisor('a', 'b', enabled=True, policy=ThresholdPolicy(),
                           max_sample_age=age)

    def test_only_explicit_admission_creates_ownership(self):
        instance = supervisor()
        for frame, workflow in ((snapshot(1.), 'primary_only'),
                                (snapshot(2., auxiliary_target=60.), 'full_bed')):
            instance.observe(frame, frame.primary.sampled_at)
            status = instance.get_status()
            self.assertEqual(status['observed_workflow'], workflow)
            self.assertEqual(status['request_status'], 'none')
            self.assertFalse(status['simulated_auxiliary_owned'])
            self.assertIs(instance.state, State.IDLE)
        for target in (0, -1, float('nan'), float('inf'), None):
            with self.subTest(target=target), self.assertRaises(ValueError):
                instance.request(target, 17, 8, 2.)
        with self.assertRaises(ValueError):
            instance.request(60., -1, 8, 2.)
        instance.request(60., 17, 8, 2.)
        self.assertIs(instance.state, State.PREFLIGHT)
        with self.assertRaises(ValueError):
            instance.request(60., 17, 8, 2.)

    def test_assist_handoff_and_no_reentry_when_temperature_drops(self):
        instance = self.enter(State.ASSISTING)
        self.assertTrue(instance.get_status()['simulated_auxiliary_owned'])
        instance.observe(snapshot(3., 59.), 3.)
        status = instance.get_status()
        self.assertEqual(status['state'], 'HANDOFF')
        self.assertEqual(status['transition_reason'], 'policy_handoff')
        self.assertEqual(status['last_transition_time'], 3.)
        self.assertFalse(status['simulated_auxiliary_owned'])
        for now in (4., 5.):
            instance.observe(snapshot(now, 40.), now)
            self.assertIs(instance.state, State.PRIMARY_ONLY)
            self.assertFalse(instance.get_status()['simulated_auxiliary_owned'])
        self.assertEqual(instance.get_status()['request_status'], 'handed_off')
        self.assertEqual(instance.get_status()['last_transition_time'], 4.)

    def test_initial_preflight_can_skip_simulated_assistance(self):
        instance = self.enter(State.PREFLIGHT)
        instance.observe(snapshot(2., 60.), 2.)
        self.assertIs(instance.state, State.HANDOFF)
        self.assertFalse(instance.get_status()['simulated_auxiliary_owned'])

    def test_cancel_every_operation_state_for_all_stop_routes(self):
        states = (State.PREFLIGHT, State.ASSISTING, State.HANDOFF,
                  State.PRIMARY_ONLY)
        for state in states:
            for reason in ('operator_cancel', 'turn_off_heaters',
                           'print_cancelled', 'power_loss_recovery'):
                with self.subTest(state=state, reason=reason):
                    instance = self.enter(state)
                    instance.cancel(reason, 5.)
                    instance.cancel('late_duplicate', 6.)
                    instance.observe(snapshot(6.), 6.)
                    status = instance.get_status()
                    self.assertEqual(status['state'], 'CANCELLED')
                    self.assertEqual(status['termination_reason'], reason)
                    self.assertEqual(status['last_transition_time'], 5.)
                    self.assertFalse(status['simulated_auxiliary_owned'])
                    instance.request(60., 17, 8, 7.)
                    self.assertIs(instance.state, State.PREFLIGHT)

    def test_same_value_revision_change_and_off_cancel_primary_request(self):
        for replacement in (dict(target_revision=18), dict(target=0.),
                            dict(target=61.)):
            with self.subTest(replacement=replacement):
                instance = self.enter(State.ASSISTING)
                frame = snapshot(3.)
                instance.observe(replace(frame, primary=replace(
                    frame.primary, **replacement)), 3.)
                self.assertIs(instance.state, State.CANCELLED)
                self.assertEqual(instance.get_status()['termination_reason'],
                                 'primary_target_replaced')

    def test_external_auxiliary_command_preserved(self):
        for state in (State.PREFLIGHT, State.ASSISTING, State.HANDOFF,
                      State.PRIMARY_ONLY):
            for target, revision in ((60., 9), (0., 9), (60., 8)):
                with self.subTest(state=state, target=target, revision=revision):
                    instance = self.enter(state)
                    frame = snapshot(5., auxiliary_target=target)
                    frame = replace(frame, auxiliary=replace(
                        frame.auxiliary, target_revision=revision))
                    instance.observe(frame, 5.)
                    status = instance.get_status()
                    self.assertEqual(status['termination_reason'],
                                     'auxiliary_ownership_conflict')
                    self.assertEqual(status['state'], 'CANCELLED')
                    self.assertEqual(status['observed_workflow'],
                                     'full_bed' if target else 'primary_only')
                    self.assertFalse(status['simulated_auxiliary_owned'])
                    instance.observe(snapshot(6.), 6.)
                    self.assertIs(instance.state, State.CANCELLED)

    def test_invalid_stale_future_missing_and_nonfinite_inputs(self):
        cases = ((None, 'missing'), (dict(valid=False), 'invalid_sample'),
                 (dict(temperature=float('nan')), 'invalid_sample'),
                 (dict(rate=float('inf')), 'invalid_sample'),
                 (dict(target=float('inf')), 'invalid_target'),
                 (dict(target=-1.), 'invalid_target'),
                 (dict(target_revision=-1), 'invalid_target'),
                 (dict(sampled_at=float('nan')), 'invalid_sample_time'),
                 (dict(sampled_at=6.), 'invalid_sample_time'),
                 (dict(sampled_at=2.9), 'stale_sample'))
        for role in ('primary', 'auxiliary'):
            for changes, reason in cases:
                with self.subTest(role=role, changes=changes):
                    instance = self.enter(State.ASSISTING)
                    frame = snapshot(5.)
                    zone = None if changes is None else replace(
                        getattr(frame, role), **changes)
                    instance.observe(replace(frame, **{role: zone}), 5.)
                    self.assertIs(instance.state, State.FAULT)
                    status = instance.get_status()
                    self.assertEqual(status['termination_reason'],
                                     '%s_%s' % (role, reason))
                    self.assertEqual(status['input_validity'][role], reason)
                    self.assertFalse(status['simulated_auxiliary_owned'])
                    with self.assertRaises(ValueError):
                        instance.request(60., 17, 8, 6.)
                    instance.observe(snapshot(7.), 7.)
                    self.assertIs(instance.state, State.FAULT)

    def test_policy_errors_and_invalid_policy_inputs_release_ownership(self):
        cases = ((lambda frame: None, {}, 'invalid_policy_decision'),
                 (lambda frame: 1 / 0, {}, 'policy_error'),
                 (None, dict(coupling=float('inf')), 'invalid_policy_inputs'),
                 (None, dict(residual_energy=float('nan')), 'invalid_policy_inputs'))
        for evaluate, changes, reason in cases:
            with self.subTest(reason=reason):
                instance = self.enter(State.ASSISTING)
                if evaluate is not None:
                    instance.policy.evaluate = evaluate
                instance.observe(replace(snapshot(3.), **changes), 3.)
                self.assertEqual(instance.get_status()['termination_reason'], reason)
                self.assertIs(instance.state, State.FAULT)
                self.assertFalse(instance.get_status()['simulated_auxiliary_owned'])

    def test_clock_regression_faults_and_invalid_stop_clock_still_cleans_up(self):
        instance = self.enter(State.ASSISTING)
        instance.observe(snapshot(1.), 1.)
        self.assertEqual(instance.get_status()['termination_reason'],
                         'invalid_event_time')
        self.assertEqual(instance.get_status()['last_transition_time'], 2.)
        instance = self.enter(State.ASSISTING)
        instance.stop('host_disconnect', float('inf'))
        self.assertIs(instance.state, State.CANCELLED)
        self.assertEqual(instance.get_status()['last_transition_time'], 2.)

    def test_fault_and_host_stop_do_not_replay_request(self):
        for state in (State.PREFLIGHT, State.ASSISTING, State.HANDOFF,
                      State.PRIMARY_ONLY):
            for reason in ('heater_verification', 'sensor_fault', 'communication_fault',
                           'emergency_shutdown', 'host_restart', 'host_disconnect'):
                with self.subTest(state=state, reason=reason):
                    instance = self.enter(state)
                    if reason.startswith('host_'):
                        instance.stop(reason, 5.)
                        self.assertIs(instance.state, State.CANCELLED)
                    else:
                        instance.fault(reason, 5.)
                        self.assertIs(instance.state, State.FAULT)
                    self.assertEqual(instance.get_status()['termination_reason'], reason)
                    instance.observe(snapshot(6.), 6.)
                    self.assertFalse(instance.get_status()['simulated_auxiliary_owned'])
                    with self.assertRaises(ValueError):
                        instance.request(60., 17, 8, 6.)
                    restarted = supervisor()
                    restarted.observe(snapshot(6.), 6.)
                    self.assertIs(restarted.state, State.IDLE)
                    self.assertFalse(restarted.get_status()['simulated_auxiliary_owned'])

    def test_status_is_read_only_json_data(self):
        instance = self.enter(State.ASSISTING)
        status = instance.get_status()
        status['input_validity']['primary'] = 'edited'
        self.assertEqual(instance.get_status()['input_validity']['primary'], 'valid')
        json.dumps(instance.get_status(), allow_nan=False)


class KlipperAdapterTest(unittest.TestCase):
    class Fixture:
        error = config_error = ValueError

        def __init__(self, options=None):
            self.options = options or {}
            self.handlers = {}
            self.heaters = {'a': object(), 'b': object()}

        def get_printer(self):
            return self

        def get(self, name, default):
            return self.options.get(name, default)

        getboolean = get

        def get_reactor(self):
            return self

        def monotonic(self):
            return 5.

        def register_event_handler(self, name, callback):
            self.handlers[name] = callback

        def lookup_object(self, name):
            if name != 'heaters':
                raise AssertionError('Unexpected object lookup: ' + name)
            return self

        def lookup_heater(self, name):
            if name not in self.heaters:
                raise self.config_error('Unknown heater: ' + name)
            return self.heaters[name]

    def enabled_fixture(self):
        return self.Fixture(dict(enabled=True, primary_heater='a',
                                 auxiliary_heater='b'))

    def test_omitted_enable_has_no_hooks_or_heater_access(self):
        fixture = self.Fixture()
        extension = thermal_assist.load_config(fixture)
        self.assertEqual(extension.get_status(5.)['state'], 'DISABLED')
        self.assertEqual(fixture.handlers, {})

    def test_missing_identity_and_identity_alias_rejected(self):
        for alias in (False, True):
            fixture = self.enabled_fixture()
            if alias:
                fixture.heaters['b'] = fixture.heaters['a']
            else:
                del fixture.heaters['b']
            thermal_assist.load_config(fixture)
            with self.assertRaises(ValueError):
                fixture.handlers['klippy:connect']()

    def test_status_only_adapter_and_existing_heater_ownership(self):
        for event, args, state, reason in (
                ('klippy:shutdown', (), 'FAULT', 'klipper_shutdown'),
                ('gcode:request_restart', (18.,), 'IDLE', 'host_restart'),
                ('klippy:disconnect', (), 'IDLE', 'host_disconnect')):
            with self.subTest(event=event):
                fixture = self.enabled_fixture()
                heater_objects = fixture.heaters.copy()
                extension = thermal_assist.load_config(fixture)
                fixture.handlers['klippy:connect']()
                status = extension.get_status(5.)
                self.assertEqual(status['state'], 'IDLE')
                self.assertIsNone(status['active_policy'])
                self.assertIsNone(status['input_validity'])
                self.assertFalse(status['production_actuation_available'])
                with self.assertRaises(ValueError):
                    extension.supervisor.request(60., 17, 8, 5.)
                fixture.handlers[event](*args)
                self.assertEqual(extension.get_status(6.)['state'], state)
                self.assertEqual(extension.get_status(6.)['stop_reason'], reason)
                self.assertEqual(extension.get_status(6.)['request_status'], 'none')
                self.assertEqual(fixture.heaters, heater_objects)


def plant_trace(coupling, policy=None):
    # Synthetic one-second steps. Coefficients and temperatures are fixture
    # values, with no calibration against a physical printer.
    instance = supervisor(policy)
    if policy is not None:
        instance.request(60., 17, 8, 0.)
    primary = auxiliary = 24.
    rate = 0.
    rows = []
    for now in range(120):
        frame = Snapshot(Zone(primary, now, 60., 17, rate=rate),
                         Zone(auxiliary, now, 0., 8), coupling=coupling,
                         residual_energy=max(auxiliary - primary, 0.))
        instance.observe(frame, now)
        assist = instance.get_status()['simulated_auxiliary_owned']
        rows.append((now, instance.state.value, primary, auxiliary, assist))
        transfer = coupling * (auxiliary - primary)
        rate = (1.25 if primary < 60. else 0.) + transfer - 0.016 * (primary - 24.)
        primary += rate
        auxiliary += (2.2 if assist else 0.) - transfer - 0.018 * (auxiliary - 24.)
    return rows


class ThermalPlantTest(unittest.TestCase):
    def test_policy_comparison_on_uncoupled_and_coupled_plants(self):
        for coupling in (0., 0.035, 0.14):
            with self.subTest(coupling=coupling):
                ordinary = plant_trace(coupling)
                threshold = plant_trace(coupling, ThresholdPolicy())
                rate_aware = plant_trace(coupling, RatePolicy())
                self.assertEqual(threshold, plant_trace(coupling, ThresholdPolicy()))
                self.assertFalse(any(row[4] for row in ordinary))
                self.assertGreater(sum(row[4] for row in threshold),
                                   sum(row[4] for row in rate_aware))
                for rows in (threshold, rate_aware):
                    handoff, = [row[0] for row in rows if row[1] == 'HANDOFF']
                    self.assertTrue(all(row[4] for row in rows[:handoff]))
                    self.assertFalse(any(row[4] for row in rows[handoff:]))
                    self.assertEqual(rows[handoff + 1][1], 'PRIMARY_ONLY')
                if coupling:
                    self.assertGreater(ordinary[25][3], 24.)
                    self.assertGreater(threshold[25][2], ordinary[25][2])
                else:
                    self.assertEqual(ordinary[25][3], 24.)
                    self.assertEqual(threshold[25][2], ordinary[25][2])


if __name__ == '__main__':
    unittest.main()
