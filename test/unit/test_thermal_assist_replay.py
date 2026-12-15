# Thermal Assist replay through real SWUF heater and command implementations.
#
# This file may be distributed under the terms of the GNU GPLv3 license.
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from klippy import klippy
from klippy.extras import (flsun_thermal_shutdown, idle_timeout, temperature_wait,
                           verify_heater)
from klippy.extras.thermal_assist_core import Decision, PolicyDecision
from klippy.extras.thermal_assist_replay import ReplayAdapter
from test_sw015_temperature_wait import Fixture


class Policy:
    name = 'fixture_threshold'

    def evaluate(self, snapshot):
        if snapshot.primary.temperature >= 58.:
            return PolicyDecision(Decision.HANDOFF, 'fixture_threshold_reached')
        return Decision.ASSIST


class ReplayFixture(Fixture):
    def __init__(self, policy):
        super().__init__(limit=1.)
        self.now = 0.
        self.loop.monotonic = lambda: self.now
        self.loop.pause = self.pause
        self.events = klippy.Printer.__new__(klippy.Printer)
        self.events.event_handlers = {}
        self.events.in_shutdown_state = False
        self.events._set_state = Mock()
        self.events.reactor = self.loop
        self.printer.invoke_shutdown.side_effect = self.events.invoke_shutdown
        self.printer.is_shutdown.side_effect = lambda: self.events.in_shutdown_state
        self.printer.send_event.side_effect = self.events.send_event
        self.printer.register_event_handler.side_effect = self.events.register_event_handler
        self.events.register_event_handler('gcode:request_restart',
                                           self.manager.turn_off_all_heaters)
        for heater in (self.inner, self.outer, self.nozzle.heater):
            heater.last_temp_time = -1.
            self.events.register_event_handler('klippy:shutdown', heater._handle_shutdown)
        self.load_macro('M140')
        self.adapter = ReplayAdapter(self.inner, self.outer, policy)
        self.adapter.bind_events(self.printer)
        self.wait_writer = None

    def pause(self, waketime):
        self.now = waketime
        if self.wait_writer is not None:
            writer, self.wait_writer = self.wait_writer, None
            writer()
        return waketime

    def command(self, script):
        self.dispatch.run_script_from_command(script)

    def acquire(self):
        return self.adapter.acquire(60., self.inner.target_generation,
                                    self.outer.target_generation, self.now)

    def start_assist(self, state='ASSISTING'):
        self.command('M140 S60 B0')
        token = self.acquire()
        if state == 'ASSISTING':
            self.read(token, 1.)
        if state in ('HANDOFF', 'PRIMARY_ONLY'):
            self.read(token, 1., 59.)
        if state == 'PRIMARY_ONLY':
            self.read(token, 2., 59.)
        self.check_state(state)
        return token

    def read(self, token, now, value=25., **kwargs):
        self.now = now
        self.sample(self.inner, value)
        self.sample(self.outer, 24.)
        return self.adapter.tick(token, now, **kwargs)

    def check_state(self, expected):
        state = self.adapter.get_status(self.now)['state']
        if state != expected:
            raise AssertionError((expected, state))

    def flsun(self):
        config = self.config('''
[flsun_thermal_shutdown]
[gcode_button power_loss]
press_gcode: _FLSUN_POWER_LOSS
[gcode_macro CANCEL_PRINT]
gcode: _FLSUN_CANCEL_PRINT {rawparams}
rename_existing: CANCEL_PRINT_BASE
''', 'flsun_thermal_shutdown')
        module = flsun_thermal_shutdown.FLSUNThermalShutdown(config)
        self.objects['print_stats'] = Mock()
        self.objects['print_stats'].get_status.return_value = {'state': 'printing'}
        name = 'filament_switch_sensor power_loss'
        self.objects[name] = Mock()
        self.objects[name].get_status.return_value = {'enabled': True}
        self.inert_commands('CANCEL_PRINT_BASE', '_FLSUN_CANCEL_PRINT_AFTER_OFF',
                            '_FLSUN_POWER_LOSS_AFTER_OFF', '_SAVE_POWER_LOSS_PARAMS',
                            '_CLEAR_POWER_LOSS_PARAMS')
        module._check_commands()
        return module


class ReplayTests(unittest.TestCase):
    def fixture(self, policy=None):
        fixture = ReplayFixture(policy or Policy())
        self.addCleanup(fixture.loop.finalize)
        return fixture

    def test_real_m140_inner_only_and_full_bed_never_implicitly_admit(self):
        f = self.fixture()
        f.command('M140 S60 B0')
        self.assertEqual((f.inner.target_temp, f.outer.target_temp), (60., 0.))
        self.assertIsNone(f.adapter.get_status(0.)['request_id'])
        f.command('M140 S60')
        generations = (f.inner.target_generation, f.outer.target_generation)
        with self.assertRaisesRegex(ValueError, 'ownership changed'):
            f.acquire()
        f.check_state('IDLE')
        self.assertEqual((f.inner.target_temp, f.outer.target_temp), (60., 60.))
        self.assertEqual((f.inner.target_generation, f.outer.target_generation),
                         generations)

    def test_acquisition_fences_both_actual_generations_and_is_single_owner(self):
        f = self.fixture()
        f.command('M140 S60 B0')
        old_primary, old_aux = f.inner.target_generation, f.outer.target_generation
        f.command('SET_HEATER_TEMPERATURE HEATER=heater_bed_2 TARGET=0')
        with self.assertRaisesRegex(ValueError, 'ownership changed'):
            f.adapter.acquire(60., old_primary, old_aux, 0.)
        f.command('M140 S60 B0')
        with self.assertRaisesRegex(ValueError, 'ownership changed'):
            f.adapter.acquire(60., old_primary, f.outer.target_generation, 0.)
        token = f.acquire()
        with self.assertRaisesRegex(ValueError, 'unavailable'):
            f.acquire()
        self.assertTrue(f.read(token, 1.))
        status = f.adapter.get_status(1.)
        self.assertEqual(status['request_id'], token.request_id)
        self.assertEqual(status['ownership_generation'], f.outer.target_generation)
        self.assertEqual(f.outer.target_temp, 0.)
        self.assertFalse(status['production_actuation_available'])

    def test_competing_writer_during_policy_evaluation_wins(self):
        f = self.fixture()
        f.command('M140 S60 B0')
        token = f.acquire()
        policy = f.adapter._supervisor.policy

        def compete(snapshot):
            # This would deadlock if evaluation retained the heater locks.
            f.command('M140 S65 B1')
            return Decision.ASSIST

        with patch.object(policy, 'evaluate', side_effect=compete):
            self.assertFalse(f.read(token, 1.))
        f.check_state('CANCELLED')
        self.assertEqual(f.adapter.get_status(1.)['cancellation_source'],
                         'auxiliary_ownership_conflict')
        self.assertFalse(f.adapter.release(token, 'delayed_cleanup', 2.))
        self.assertEqual(f.outer.target_temp, 65.)

    def test_synchronous_emergency_during_policy_discards_pending_handoff(self):
        f = self.fixture()
        f.command('M140 S60 B0')
        token = f.acquire()
        policy = f.adapter._supervisor.policy

        def emergency(snapshot):
            f.command('M112')
            return PolicyDecision(Decision.HANDOFF, 'too_late')

        with patch.object(policy, 'evaluate', side_effect=emergency):
            self.assertFalse(f.read(token, 1.))
        status = f.adapter.get_status(1.)
        self.assertEqual(status['state'], 'FAULT')
        self.assertEqual(status['termination_reason'], 'klipper_shutdown')
        self.assertIsNone(status['handoff_rationale'])

    def test_existing_safety_inhibit_blocks_acquisition_and_demand(self):
        f = self.fixture()
        f.command('M140 S60 B0')
        f.outer.phase1_inhibit = True
        with self.assertRaisesRegex(ValueError, 'admission inhibited'):
            f.acquire()
        f.outer.phase1_inhibit = False
        token = f.acquire()
        self.assertTrue(f.read(token, 1.))
        f.outer.phase1_inhibit = True
        self.assertFalse(f.adapter.allows_demand(token, 2.))
        self.assertEqual(f.adapter.get_status(2.)['cancellation_source'],
                         'heater_admission_inhibited')
        self.assertEqual((f.inner.target_temp, f.outer.target_temp), (60., 0.))

    def test_same_value_writes_and_full_bed_takeover_fence_pending_demand(self):
        for command, reason in (
                ('M140 S60 B0', 'primary_target_replaced'),
                ('M140 S0 B1', 'auxiliary_ownership_conflict'),
                ('M140 S60', 'auxiliary_ownership_conflict')):
            with self.subTest(command=command):
                f = self.fixture()
                token = f.start_assist()
                f.command(command)
                status = f.adapter.get_status(1.)
                self.assertFalse(status['simulated_auxiliary_owned'])
                self.assertEqual(status['state'], 'ASSISTING')
                self.assertFalse(f.read(token, 2.))
                self.assertEqual(f.adapter.get_status(2.)['cancellation_source'], reason)
                if command == 'M140 S60':
                    self.assertEqual((f.inner.target_temp, f.outer.target_temp), (60., 60.))

    def test_explicit_handoff_drops_ownership_and_keeps_primary_command(self):
        f = self.fixture()
        token = f.start_assist()
        primary_generation = f.inner.target_generation
        self.assertFalse(f.read(token, 2., 59.))
        status = f.adapter.get_status(2.)
        self.assertEqual(status['state'], 'HANDOFF')
        self.assertIsNone(status['ownership_generation'])
        self.assertEqual(status['handoff_rationale'], 'fixture_threshold_reached')
        self.assertEqual(status['last_valid_observation']['primary_temperature'], 59.)
        self.assertFalse(f.read(token, 3., 40.))
        f.check_state('PRIMARY_ONLY')
        self.assertEqual((f.inner.target_temp, f.inner.target_generation),
                         (60., primary_generation))

    def test_old_token_and_out_of_order_callbacks_cannot_touch_new_request(self):
        f = self.fixture()
        old = f.start_assist()
        self.assertTrue(f.adapter.release(old, 'operator_cancel', 1.))
        f.command('M140 S60 B0')
        new = f.acquire()
        self.assertTrue(f.read(new, 2.))
        self.assertFalse(f.adapter.tick(new, 1.5))
        self.assertFalse(f.adapter.tick(new, 2.))
        self.assertFalse(f.adapter.tick(old, 30.))
        self.assertFalse(f.adapter.release(old, 'delayed_cleanup', 30.))
        status = f.adapter.get_status(2.)
        self.assertEqual(status['request_id'], new.request_id)
        self.assertTrue(status['simulated_auxiliary_owned'])

    def test_queued_demand_rechecks_generation_and_sample_age_at_consumption(self):
        for switched in (False, True):
            with self.subTest(switched=switched):
                f = self.fixture()
                token = f.start_assist()
                self.assertTrue(f.adapter.allows_demand(token, 1.))
                if switched:
                    f.command('M140 S60 B0')
                    self.assertFalse(f.adapter.allows_demand(token, 1.))
                    f.check_state('CANCELLED')
                else:
                    self.assertTrue(f.adapter.allows_demand(token, 8.))
                    self.assertFalse(f.adapter.allows_demand(token, 8.01))
                    f.check_state('FAULT')
                self.assertFalse(f.adapter.allows_demand(token, 9.))

    def test_release_is_conditional_in_each_operation_state(self):
        for state in ('PREFLIGHT', 'ASSISTING', 'HANDOFF', 'PRIMARY_ONLY'):
            with self.subTest(state=state):
                f = self.fixture()
                token = f.start_assist(state)
                f.command('M140 S71 B1')
                newer = f.outer.target_generation
                self.assertTrue(f.adapter.release(token, 'operator_cancel', f.now))
                self.assertFalse(f.adapter.tick(token, f.now + 1.))
                self.assertFalse(f.adapter.release(token, 'duplicate', f.now + 2.))
                self.assertEqual((f.outer.target_temp, f.outer.target_generation),
                                 (71., newer))

    def test_real_idle_timer_and_m140_cancel_during_assistance_and_handoff(self):
        for state in ('ASSISTING', 'HANDOFF'):
            with self.subTest(state=state):
                f = self.fixture()
                token = f.start_assist(state)
                config = f.config('[idle_timeout]\ntimeout: 1800\ngcode: M140 S0',
                                  'idle_timeout')
                idle = idle_timeout.IdleTimeout(config)
                idle.toolhead = f.toolhead
                f.toolhead.check_busy.side_effect = lambda now: (.63, now, True)
                idle.state = 'Ready'
                f.now = 1800.5
                self.assertAlmostEqual(idle.timeout_handler(f.now), 1800.63)
                self.assertTrue(f.adapter.get_status(f.now)['request_id'])
                f.now = 1800.63
                self.assertEqual(idle.timeout_handler(f.now), f.loop.NEVER)
                self.assertEqual(idle.state, 'Idle')
                self.assertEqual(f.adapter.get_status(f.now)['cancellation_source'],
                                 'idle_timeout')
                self.assertEqual((f.inner.target_temp, f.outer.target_temp), (0., 0.))
                self.assertFalse(f.read(token, 1801.))
                f.command('M140 S72 B1')
                newer = f.outer.target_generation
                self.assertFalse(f.adapter.release(token, 'delayed_cleanup', 1802.))
                self.assertEqual((f.outer.target_temp, f.outer.target_generation),
                                 (72., newer))
                f.command('M140 S0 B1\nM140 S60 B0')
                self.assertFalse(f.read(token, 1803.))
                new = f.acquire()
                self.assertIsNot(token, new)
                self.assertTrue(f.read(new, 1804.))

    def test_real_global_off_and_flsun_cancel_and_power_loss(self):
        for command in ('TURN_OFF_HEATERS', 'CANCEL_PRINT', '_FLSUN_POWER_LOSS'):
            with self.subTest(command=command):
                f = self.fixture()
                if command != 'TURN_OFF_HEATERS':
                    f.flsun()
                if command == 'CANCEL_PRINT':
                    f.dispatch.register_command('CANCEL_PRINT_BASE', None)
                    f.load_macro('CANCEL_PRINT')
                token = f.start_assist()
                f.command(command)
                self.assertFalse(f.read(token, 2.))
                f.check_state('CANCELLED')
                self.assertEqual((f.inner.target_temp, f.outer.target_temp), (0., 0.))
                f.command('M140 S73')
                self.assertFalse(f.read(token, 3.))
                self.assertEqual((f.inner.target_temp, f.outer.target_temp), (73., 73.))

    def test_emergency_verify_heater_fault_and_restart_real_dispatch(self):
        for operation, expected in (('M112', 'FAULT'), ('verify', 'FAULT'),
                                    ('RESTART', 'CANCELLED')):
            with self.subTest(operation=operation):
                f = self.fixture()
                token = f.start_assist()
                if operation == 'verify':
                    verify = verify_heater.HeaterCheck(
                        f.config('[verify_heater heater_bed]\nmax_error: 1',
                                 'verify_heater heater_bed'))
                    verify.heater = f.inner
                    verify.last_target = f.inner.target_temp
                    self.assertEqual(verify.check_event(f.now), f.loop.NEVER)
                else:
                    f.command(operation)
                self.assertFalse(f.read(token, 2.))
                f.check_state(expected)
                fresh_host = ReplayAdapter(f.inner, f.outer, Policy())
                self.assertFalse(fresh_host.tick(token, 2.))
                self.assertEqual(fresh_host.get_status(2.)['state'], 'IDLE')

    def test_actual_bounded_wait_ownership_and_cleanup_preserve_newer_writer(self):
        for replace_target in (False, True):
            with self.subTest(replace_target=replace_target):
                f = self.fixture()
                token = f.start_assist()
                if replace_target:
                    f.wait_writer = lambda: f.outer.set_temp(65.)
                with self.assertRaises(f.printer.command_error):
                    f.command('SET_HEATER_TEMPERATURE HEATER=heater_bed_2 TARGET=60 WAIT=1')
                self.assertEqual(f.outer.target_temp, 65. if replace_target else 0.)
                self.assertFalse(f.read(token, 3.))
                f.check_state('CANCELLED')

    def test_m190_failed_wait_remains_authoritative_global_off(self):
        f = self.fixture()
        token = f.start_assist()
        f.wait_writer = lambda: f.outer.set_temp(63.)
        with self.assertRaisesRegex(f.printer.command_error, 'M190 bed wait timed out'):
            f.command('M190 S60 B0')
        self.assertTrue(all(h.target_temp == 0. for h in f.manager.heaters.values()))
        self.assertFalse(f.adapter.allows_demand(token, f.now))
        f.check_state('CANCELLED')
        f.command('M140 S73 B1')
        self.assertFalse(f.adapter.release(token, 'delayed_cleanup', f.now))
        self.assertEqual(f.outer.target_temp, 73.)

    def test_fault_during_acquisition_never_publishes_a_token(self):
        f = self.fixture()
        f.command('M140 S60 B0')
        with patch.object(f.adapter, '_targets_locked', side_effect=RuntimeError('fixture')):
            with self.assertRaisesRegex(RuntimeError, 'fixture'):
                f.acquire()
        f.check_state('FAULT')
        self.assertIsNone(f.adapter.get_status(0.)['request_id'])
        with self.assertRaisesRegex(ValueError, 'unavailable'):
            f.acquire()

    def test_stale_invalid_and_derived_sample_provenance_fail_closed(self):
        for problem in ('stale', 'future', 'invalid', 'derived'):
            with self.subTest(problem=problem):
                f = self.fixture()
                token = f.start_assist()
                f.now = 10.
                f.sample(f.inner, 25.)
                if problem == 'future':
                    f.outer.wait_sample = (11., 24.)
                elif problem == 'invalid':
                    f.outer.wait_sample = (10., float('nan'))
                elif problem == 'derived':
                    source = (10., 24.)
                    window = temperature_wait.MeasurementWindow(
                        10., 10., ((lambda: (10., 23.), source),))
                    f.outer.wait_sample = (window, 24.)
                self.assertFalse(f.adapter.tick(token, f.now))
                f.check_state('FAULT')
                reason = f.adapter.get_status(10.)['termination_reason']
                self.assertEqual(reason, ('auxiliary_stale_sample' if problem == 'stale'
                                          else 'auxiliary_invalid_sample'))

    def test_nonfinite_policy_inputs_fault_and_ordinary_targets_are_unchanged(self):
        for options in (dict(primary_rate=float('nan')), dict(coupling=float('inf')),
                        dict(residual_energy=float('-inf'))):
            with self.subTest(options=options):
                f = self.fixture()
                token = f.start_assist()
                self.assertFalse(f.read(token, 2., **options))
                f.check_state('FAULT')
                self.assertEqual((f.inner.target_temp, f.outer.target_temp), (60., 0.))
