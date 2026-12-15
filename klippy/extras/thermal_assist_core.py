# Inert supervisory lifecycle for Thermal Assist.
#
# This file may be distributed under the terms of the GNU GPLv3 license.
from dataclasses import dataclass
from enum import Enum
import math
from typing import Optional


class State(Enum):
    DISABLED = 'DISABLED'
    IDLE = 'IDLE'
    PREFLIGHT = 'PREFLIGHT'
    ASSISTING = 'ASSISTING'
    HANDOFF = 'HANDOFF'
    PRIMARY_ONLY = 'PRIMARY_ONLY'
    CANCELLED = 'CANCELLED'
    FAULT = 'FAULT'


class Decision(Enum):
    ASSIST = 'assist'
    HANDOFF = 'handoff'


@dataclass(frozen=True)
class PolicyDecision:
    decision: Decision
    rationale: str


@dataclass(frozen=True)
class Zone:
    temperature: float
    sampled_at: float
    target: float
    target_revision: int
    valid: bool = True
    rate: Optional[float] = None


@dataclass(frozen=True)
class Snapshot:
    primary: Zone
    auxiliary: Zone
    coupling: Optional[float] = None
    residual_energy: Optional[float] = None


def _finite(value):
    return type(value) in (int, float) and -math.inf < value < math.inf


def _revision(value):
    return type(value) is int and value >= 0


def _target(value):
    return _finite(value) and value >= 0


def validate_names(primary, auxiliary, enabled):
    for name in (primary, auxiliary):
        if name is None and not enabled:
            continue
        if (not isinstance(name, str) or len(name.split()) != 1
                or name.strip() != name):
            raise ValueError('Thermal Assist requires a heater short name for each role')
    if primary is not None and primary == auxiliary:
        raise ValueError('Thermal Assist heater identities must be distinct')


class Supervisor:
    # A policy provides a name and evaluate(snapshot) -> Decision.
    # The caller owns the clock and all observation / event ordering.
    def __init__(self, primary=None, auxiliary=None, *, enabled=False,
                 policy=None, max_sample_age=None, eventtime=0.):
        validate_names(primary, auxiliary, enabled)
        if not _finite(eventtime):
            raise ValueError('Invalid initial event time')
        if policy is not None and (
                not isinstance(policy.name, str) or not policy.name
                or not callable(policy.evaluate) or not _finite(max_sample_age)
                or max_sample_age <= 0):
            raise ValueError('Offline policy requires a name and positive sample age')
        self.primary = primary
        self.auxiliary = auxiliary
        self.policy = policy
        self.max_sample_age = max_sample_age
        self.state = State.IDLE if enabled else State.DISABLED
        self.transition_reason = 'initialized'
        self.last_transition = self._clock = eventtime
        self.termination_reason = None
        self.inputs = None
        self.last_valid_observation = None
        self.handoff_rationale = None
        self.workflow = 'unknown'
        self.stop_reason = None
        self._request = None
        self._request_outcome = 'none'

    def _transition(self, state, reason):
        self.state = state
        self.transition_reason = reason
        self.last_transition = self._clock

    def _end(self, state, reason):
        if self._request is not None:
            self._request_outcome = state.value.lower()
        self._request = None
        self.termination_reason = reason
        self._transition(state, reason)

    def request(self, target, primary_revision, auxiliary_revision, eventtime):
        # Revisions identify the primary request and the auxiliary's expected
        # off state. Writers must increment them even on a same-value write.
        if (self.stop_reason is not None or self.policy is None
                or self.state not in (State.IDLE, State.CANCELLED)):
            raise ValueError('Thermal Assist request unavailable')
        if not (_target(target) and target > 0 and _revision(primary_revision)
                and _revision(auxiliary_revision)):
            raise ValueError('Invalid Thermal Assist request target or revision')
        if not _finite(eventtime) or eventtime < self._clock:
            raise ValueError('Invalid Thermal Assist request time')
        self._clock = eventtime
        self._request = (target, primary_revision, auxiliary_revision)
        self._request_outcome = 'none'
        self.inputs = None
        self.last_valid_observation = None
        self.handoff_rationale = None
        self.termination_reason = None
        self._transition(State.PREFLIGHT, 'explicit_request')

    def _validity(self, zone, eventtime):
        if zone is None:
            return 'missing'
        if (zone.valid is not True or not _finite(zone.temperature)
                or (zone.rate is not None and not _finite(zone.rate))):
            return 'invalid_sample'
        if not _target(zone.target) or not _revision(zone.target_revision):
            return 'invalid_target'
        if not _finite(zone.sampled_at) or zone.sampled_at > eventtime:
            return 'invalid_sample_time'
        if eventtime - zone.sampled_at > self.max_sample_age:
            return 'stale_sample'
        return 'valid'

    def observe(self, snapshot, eventtime):
        if (self.stop_reason is not None or self.state is State.DISABLED
                or self.policy is None):
            return
        if not _finite(eventtime) or eventtime < self._clock:
            self.fault('invalid_event_time', self._clock)
            return
        self._clock = eventtime
        primary, auxiliary = snapshot.primary, snapshot.auxiliary
        self.inputs = {role: self._validity(zone, eventtime)
                       for role, zone in (('primary', primary),
                                          ('auxiliary', auxiliary))}
        valid_targets = all(zone is not None and _target(zone.target)
                            for zone in (primary, auxiliary))
        self.workflow = 'unknown'
        if valid_targets:
            if primary.target and auxiliary.target:
                self.workflow = 'full_bed'
            elif primary.target:
                self.workflow = 'primary_only'
            elif auxiliary.target:
                self.workflow = 'auxiliary_only'
            else:
                self.workflow = 'off'
        context_valid = all(value is None or _finite(value)
                            for value in (snapshot.coupling, snapshot.residual_energy))
        self.inputs['policy_context'] = 'valid' if context_valid else 'invalid'
        if context_valid and self.inputs['primary'] == self.inputs['auxiliary'] == 'valid':
            self.last_valid_observation = {
                'eventtime': eventtime,
                'primary_sample_time': primary.sampled_at,
                'primary_temperature': primary.temperature,
                'auxiliary_sample_time': auxiliary.sampled_at,
                'auxiliary_temperature': auxiliary.temperature,
            }
        if self._request is None:
            return
        for role in ('primary', 'auxiliary'):
            validity = self.inputs[role]
            if validity != 'valid':
                self._end(State.FAULT, '%s_%s' % (role, validity))
                return
        if not context_valid:
            self._end(State.FAULT, 'invalid_policy_inputs')
            return

        target, primary_revision, auxiliary_revision = self._request
        if auxiliary.target != 0 or auxiliary.target_revision != auxiliary_revision:
            self._end(State.CANCELLED, 'auxiliary_ownership_conflict')
            return
        if primary.target != target or primary.target_revision != primary_revision:
            self._end(State.CANCELLED, 'primary_target_replaced')
            return
        if self.state is State.PRIMARY_ONLY:
            return
        if self.state is State.HANDOFF:
            self._transition(State.PRIMARY_ONLY, 'handoff_complete')
            return
        request = self._request
        try:
            decision = self.policy.evaluate(snapshot)
        except Exception:
            if self._request is request:
                self._end(State.FAULT, 'policy_error')
            return
        if self._request is not request:
            # A synchronous lifecycle callback can revoke the request while
            # the policy is evaluating. Discard its result in that case.
            return
        rationale = 'policy_handoff'
        if isinstance(decision, PolicyDecision):
            rationale = decision.rationale
            decision = decision.decision
            if not isinstance(rationale, str) or not rationale.strip():
                self._end(State.FAULT, 'invalid_policy_decision')
                return
        if decision is Decision.HANDOFF:
            self.handoff_rationale = rationale
            self._transition(State.HANDOFF, 'policy_handoff')
        elif decision is Decision.ASSIST:
            if self.state is State.PREFLIGHT:
                self._transition(State.ASSISTING, 'preflight_passed')
        else:
            self._end(State.FAULT, 'invalid_policy_decision')

    def _event_time(self, eventtime):
        # An invalid stop timestamp must never prevent cleanup.
        if _finite(eventtime) and eventtime >= self._clock:
            self._clock = eventtime

    def cancel(self, reason, eventtime):
        if self._request is not None:
            self._event_time(eventtime)
            self._end(State.CANCELLED, reason)

    def fault(self, reason, eventtime):
        if self.state not in (State.DISABLED, State.FAULT) and self.stop_reason is None:
            self._event_time(eventtime)
            self.inputs = None
            self.workflow = 'unknown'
            self._end(State.FAULT, reason)

    def stop(self, reason, eventtime):
        # Restart/disconnect is final for this instance, even when idle.
        self.cancel(reason, eventtime)
        if self.stop_reason is None:
            self.stop_reason = reason
        self.inputs = None
        self.workflow = 'unknown'

    def get_status(self):
        return {
            'state': self.state.value,
            'primary_heater': self.primary,
            'auxiliary_heater': self.auxiliary,
            'request_status': {
                State.PREFLIGHT: 'pending',
                State.ASSISTING: 'active',
                State.HANDOFF: 'releasing',
                State.PRIMARY_ONLY: 'handed_off',
            }.get(self.state, self._request_outcome),
            'active_policy': None if self.policy is None else self.policy.name,
            'transition_reason': self.transition_reason,
            'termination_reason': self.termination_reason,
            'input_validity': None if self.inputs is None else dict(self.inputs),
            'last_transition_time': self.last_transition,
            'observed_workflow': self.workflow,
            'simulated_auxiliary_owned': self.state is State.ASSISTING,
            'last_valid_observation': (None if self.last_valid_observation is None
                                       else dict(self.last_valid_observation)),
            'handoff_rationale': self.handoff_rationale,
            'request_id': None,
            'ownership_generation': None,
            'cancellation_source': (self.termination_reason
                                    if self.state is State.CANCELLED else None),
            'production_actuation_available': False,
            'stop_reason': self.stop_reason,
        }
