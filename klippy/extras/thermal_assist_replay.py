# Inert SWUF target-generation adapter for offline Thermal Assist replay.
#
# This file may be distributed under the terms of the GNU GPLv3 license.
from dataclasses import dataclass
import math
from threading import RLock

from . import temperature_wait
from .thermal_assist_core import Snapshot, State, Supervisor, Zone, _finite


@dataclass(frozen=True, eq=False)
class RequestToken:
    request_id: int
    target: float
    primary_generation: int
    auxiliary_generation: int


class ReplayAdapter:
    """Fence an internal shadow lease against SWUF's real target writes.

    The only effect is a boolean simulated demand. No heater write method
    is called, including on release. This module has no Klipper loader.
    """
    def __init__(self, primary, auxiliary, policy, eventtime=0.):
        if primary is auxiliary or primary.lock is auxiliary.lock:
            raise ValueError('Thermal Assist needs two independent heater locks')
        self._primary = primary
        self._auxiliary = auxiliary
        # Canonical lock order even when another replay reverses zone roles.
        self._first, self._second = sorted((primary, auxiliary), key=id)
        self._guard = RLock()
        self._supervisor = Supervisor(
            primary.short_name, auxiliary.short_name, enabled=True, policy=policy,
            max_sample_age=temperature_wait.MAX_SAMPLE_AGE, eventtime=eventtime)
        self._token = None
        self._sequence = 0
        self._last_tick = None

    def _targets_locked(self):
        primary, auxiliary = self._primary, self._auxiliary
        return (primary.target_temp, primary.target_generation,
                auxiliary.target_temp, auxiliary.target_generation)

    def _inhibited_locked(self):
        return self._primary.phase1_inhibit or self._auxiliary.phase1_inhibit

    def acquire(self, target, primary_generation, auxiliary_generation, eventtime):
        """Establish the request and off-generation precondition atomically.

        The caller supplies generations captured by the explicit requester.
        A newer writer wins even if it wrote the same numeric target.
        """
        with self._guard:
            with self._first.lock, self._second.lock:
                try:
                    existing = self._targets_locked()
                    inhibited = self._inhibited_locked()
                except Exception:
                    self._supervisor.fault('ownership_snapshot_failed', eventtime)
                    self._token = None
                    raise
                if inhibited:
                    raise ValueError('Thermal Assist heater admission inhibited')
                if existing != (target, primary_generation, 0., auxiliary_generation):
                    raise ValueError('Thermal Assist target ownership changed')
                self._supervisor.request(
                    target, primary_generation, auxiliary_generation, eventtime)
                self._sequence += 1
                self._token = RequestToken(self._sequence, target,
                                           primary_generation, auxiliary_generation)
                self._last_tick = None
                return self._token

    def _fence_locked(self, token, eventtime):
        try:
            target, primary, aux_target, auxiliary = self._targets_locked()
            inhibited = self._inhibited_locked()
        except Exception:
            self._supervisor.fault('ownership_snapshot_failed', eventtime)
        else:
            if inhibited:
                self._supervisor.cancel('heater_admission_inhibited', eventtime)
            elif (aux_target, auxiliary) != (0., token.auxiliary_generation):
                self._supervisor.cancel('auxiliary_ownership_conflict', eventtime)
            elif (target, primary) != (token.target, token.primary_generation):
                self._supervisor.cancel('primary_target_replaced', eventtime)
            else:
                return True
        self._token = None
        return False

    @staticmethod
    def _zone(heater, eventtime, target, generation, rate):
        sample = heater.get_wait_sample()
        if sample is None:
            return Zone(0., eventtime, target, generation, valid=False)
        clock = heater.mcu_pwm.get_mcu().estimated_print_time
        print_time = clock(eventtime)
        first, last = temperature_wait.origin_times(sample[0])
        if (not all(math.isfinite(value) for value in (first, last, print_time))
                or first > last):
            return Zone(0., eventtime, target, generation, valid=False)
        sampled_at = eventtime - (print_time - first)
        value = temperature_wait.fresh_value(sample, print_time)
        if value is None:
            # Keep genuine age expiry distinguishable from invalid provenance.
            stale = (first <= last <= print_time
                     and print_time - first > temperature_wait.MAX_SAMPLE_AGE)
            return Zone(sample[1], sampled_at, target, generation, valid=stale,
                        rate=rate)
        return Zone(value, sampled_at, target, generation, rate=rate)

    def tick(self, token, eventtime, primary_rate=None, auxiliary_rate=None,
             coupling=None, residual_energy=None):
        with self._guard:
            if self._token is None or token is not self._token:
                return False
            if not _finite(eventtime):
                self._supervisor.fault('invalid_event_time', eventtime)
                self._token = None
                return False
            # A duplicate or delayed callback has no authority to change state.
            if self._last_tick is not None and eventtime <= self._last_tick:
                return False
            self._last_tick = eventtime
            with self._first.lock, self._second.lock:
                if not self._fence_locked(token, eventtime):
                    return False
            try:
                snapshot = Snapshot(
                    self._zone(self._primary, eventtime, token.target,
                               token.primary_generation, primary_rate),
                    self._zone(self._auxiliary, eventtime, 0.,
                               token.auxiliary_generation, auxiliary_rate),
                    coupling, residual_energy)
            except Exception:
                if self._token is token:
                    self._supervisor.fault('sample_read_failed', eventtime)
                    self._token = None
                return False
            if self._token is not token:
                return False
            # The policy runs with neither heater lock held. Fence again before
            # publishing demand because ordinary writers may have run meanwhile.
            self._supervisor.observe(snapshot, eventtime)
            if self._token is not token:
                return False
            if self._supervisor.state in (State.CANCELLED, State.FAULT):
                self._token = None
                return False
            with self._first.lock, self._second.lock:
                return (self._fence_locked(token, eventtime)
                        and self._supervisor.state is State.ASSISTING)

    def allows_demand(self, token, eventtime):
        """Revalidate a queued demand at its consumption point."""
        with self._guard, self._first.lock, self._second.lock:
            if self._token is None or token is not self._token:
                return False
            if not self._fence_locked(token, eventtime):
                return False
            if self._supervisor.state is not State.ASSISTING:
                return False
            observation = self._supervisor.last_valid_observation
            if not _finite(eventtime) or eventtime < observation['eventtime']:
                return False
            oldest = min(observation['primary_sample_time'],
                         observation['auxiliary_sample_time'])
            if eventtime - oldest > temperature_wait.MAX_SAMPLE_AGE:
                self._supervisor.fault('demand_sample_expired', eventtime)
                self._token = None
                return False
            return True

    def release(self, token, reason, eventtime):
        """Conditionally release only this request's shadow lease."""
        with self._guard:
            if self._token is None or token is not self._token:
                return False
            self._supervisor.cancel(reason, eventtime)
            self._token = None
            return True

    def cancel(self, reason, eventtime):
        """Authoritative lifecycle cancellation, independent of token age."""
        with self._guard:
            self._supervisor.cancel(reason, eventtime)
            self._token = None

    def stop(self, reason, eventtime, fault=False):
        with self._guard:
            if fault:
                self._supervisor.fault(reason, eventtime)
            self._supervisor.stop(reason, eventtime)
            self._token = None

    def bind_events(self, printer):
        """Use the real Klipper event names in a disposable replay fixture."""
        now = printer.get_reactor().monotonic
        for event, callback in (
                ('idle_timeout:idle', lambda _: self.cancel('idle_timeout', now())),
                ('gcode:request_restart', lambda _: self.stop('host_restart', now())),
                ('klippy:disconnect', lambda: self.stop('host_disconnect', now())),
                ('klippy:shutdown', lambda: self.stop('klipper_shutdown', now(), fault=True))):
            printer.register_event_handler(event, callback)

    def get_status(self, eventtime):
        with self._guard, self._first.lock, self._second.lock:
            # A status read must not advance the lifecycle. Mask demand if a
            # writer changed a target and the next tick has yet to reconcile it.
            status = self._supervisor.get_status()
            token = self._token
            if token is not None:
                status['request_id'] = token.request_id
                owned = (status['simulated_auxiliary_owned']
                         and not self._inhibited_locked()
                         and self._targets_locked()
                         == (token.target, token.primary_generation, 0.,
                             token.auxiliary_generation))
                status['simulated_auxiliary_owned'] = owned
                if owned:
                    status['ownership_generation'] = token.auxiliary_generation
            return status
