# Thermal Assist M0

Thermal Assist is an experimental Klipper extension for explicitly requested
warmup assistance where two bed heaters are thermally coupled. The supervisor
models a short-lived auxiliary request and a one-way handoff to primary-only
operation. In M0 this lifecycle runs on synthetic inputs. The loadable Klipper
adapter exposes status and validates configured identities. It has no live
assist command, telemetry polling, heater output, or automatic admission.

## Configuration model

Omit the section for ordinary operation with no Thermal Assist object. A
configured section defaults to `enabled: false`. The following is an example
for a Klipper fixture with two existing heaters and arbitrary short names.

```ini
[thermal_assist]
enabled: false
primary_heater: test_primary
auxiliary_heater: test_auxiliary
```

With `enabled: true`, both names are required and must resolve to distinct
registered heater objects at Klipper connect. Use Klipper registry short
names, which are the final tokens in the configured heater section names.
Enabling this section makes the M0 status object available in `IDLE` after
initialization, with no admitted request and no policy configured. M0 defines
no production settings for temperature, power, duration or policy tuning.
The software currently has no authority to change any heater target.

## Supervisor and ownership

The offline caller serializes input and lifecycle events on one monotonic
clock. A target revision identifies a write by generation, including writes
that repeat the same numeric target. An explicit request carries the
positive primary target, the revision of that primary request, and the
expected revision of the unclaimed, zero-target auxiliary. The caller
supplies both zones to preflight. Observing an ordinary primary-only or
full-bed target tuple never creates an assist request.

| State | Entry and behavior |
| --- | --- |
| `DISABLED` | Default. No assist admission or ownership. |
| `IDLE` | Enabled, with no request. Explicit admission requires an offline policy. |
| `PREFLIGHT` | A fresh explicit request was accepted. The next observation validates both zones and checks target revisions and auxiliary availability. A valid policy decision can start simulated assistance or proceed directly to handoff. |
| `ASSISTING` | This request owns the simulated auxiliary demand. Each valid observation rechecks ownership and evaluates the policy. |
| `HANDOFF` | The policy relinquished simulated demand immediately. The next valid observation with the original target revisions advances to `PRIMARY_ONLY`. |
| `PRIMARY_ONLY` | The handed-off request remains observable for its original primary target. There is no route back to assistance for that request. |
| `CANCELLED` | Explicit cancellation or target/ownership replacement ended the request. A fresh request is required for any new assistance. |
| `FAULT` | Invalid telemetry, policy failure or a reported system fault ended the request. The fault is latched for this supervisor instance. |

Global off, print cancellation and power-loss recovery are explicit
cancellation events in the fixture API. Replacement of either target
revision ends the assist even if the new target is numerically identical. A
nonzero ordinary auxiliary target also ends the assist and remains externally
owned. Terminal transitions discard the simulated demand. The supervisor
owns no primary target and never clears another caller's auxiliary request.
A fault or host stop releases the simulated demand, and a stopped instance
rejects admission. A newly constructed supervisor has no saved request.
No status or replayed measurement can resurrect one.

M0's Klipper adapter listens for shutdown, restart and disconnect solely to
expose lifecycle status. There is no live request to cancel. The adapter
does not wrap G-code commands, infer cancellation from client state, store
configuration or requests, or insert callbacks into heater verification,
PID, or the SWUF wait/recovery paths.

## Integration boundaries

| Existing behavior | M0 handling and M1 integration requirement |
| --- | --- |
| `verify_heater`, sensor and MCU faults, emergency shutdown | Existing checks own shutdown. M0 feeds simulated faults directly and observes host shutdown through the stock event. M1 needs qualified fault delivery and must preserve existing MCU protection and verifier behavior. |
| Non-finite targets and stale samples | The offline supervisor validates finite targets and rejects missing, invalid, future or stale readings. M1 needs the original measurement timestamps and validity, including multi-MCU clock alignment and combined-sensor provenance. The rounded heater status temperature is insufficient. SWUF's bounded wait sample path is relevant existing code. |
| `TURN_OFF_HEATERS`, print cancellation and power-loss recovery | Existing handlers retain all effects. Any M1 actuation layer must invalidate ownership at the progressing command boundaries, including SWUF's FLSUN-specific off-first paths, and must start inactive after recovery. |
| Target replacement and bounded waits | M0 models target revisions without touching heater internals. SWUF already uses target generations and conditional cleanup for bounded waits. M1 must arbitrate with all writers, including repeated values, normal full-bed operation and nested workflows, with atomic compare-and-release semantics. Keep the existing timeout, ownership and cleanup contracts. |
| Restart and disconnect | The loadable adapter stops its current instance and the next load starts empty. M1 must also verify behavior under process death and lost communication, when host callbacks may never run. |

Software off commands and zero reported duty describe commanded state.
Independent interruption of electrical load requires physical evidence.

## Policy and status interfaces

An offline policy supplies a stable `name` and an `evaluate(snapshot)`
method returning `Decision.ASSIST` or `Decision.HANDOFF`. The immutable
snapshot carries each zone's measured temperature, sample time, validity,
current ordinary target, revision and optional rate. Coupling and residual
energy estimates are optional. The supervisor checks the supplied data
before invoking a policy. A policy may hold fixture-specific constraints in
its constructor and must handle absent optional values. Policy exceptions
and invalid decisions end the request in `FAULT`. A decision can only change
the simulated demand. It cannot set a target or duty.

Klipper's standard `get_status(eventtime)` publishes the `thermal_assist`
object when the section is present. The JSON-compatible schema includes
`state`, heater identities, `request_status`, `active_policy`,
`transition_reason`, `termination_reason`, `input_validity`,
`last_transition_time`, `observed_workflow`, `simulated_auxiliary_owned`,
`production_actuation_available` and `stop_reason`. The transition clock
is host monotonic seconds. Null indicates unavailable or inapplicable data.
The native adapter exposes no input validity or observed ordinary workflow
because it provides no telemetry source. Standard Klipper object query
and subscription are the intended client surfaces for Moonraker and
Klipipe/PHASEGLASS. M0 requires none of those clients and changes none of them.

The adapter uses Klipper's module loader, reactor clock, heater lookup, event
registration and status interfaces. The state machine imports only Python's
standard library and knows no SWUF or FLSUN names. A future upstream port
would need a heater ownership and freshness adapter appropriate to that
Klipper version. Upstream runtime qualification is outside M0.

## Offline checks and M1 gates

Run the focused tests from the SWUF root.

```sh
python3 -m unittest discover -s test/unit -p test_thermal_assist.py -v
```

The suite covers admission, configuration, lifecycle events, ownership
conflicts, target generations, telemetry and policy failure, terminal cleanup,
read-only status and the native adapter's inert behavior. The two-zone fixture
compares primary-only, threshold and rate-aware trajectories at three synthetic
coupling strengths. It records the state and both temperatures on every model
step. Its heater gains, transfer terms, sample age and thresholds are test
inputs. They provide no estimates or limits for a real bed.

The retained Shockwave 60 °C runs show passive heating of the uncommanded
zone during primary-only operation and different warmup behavior during
combined operation. Their initial conditions differed. M0 uses the observed
coupling as a design input and does not fit a predictive model or choose
production parameters.

The recommended M1 work is an offline actuation-adapter design and
qualification of ownership arbitration, cancellation and recovery against
every writer and lifecycle route. Before live trials, separately approve the
test plan, instrumentation, safety limits, abort and rollback criteria.
Identify and verify the individual loads, combined supply/relay capability,
sensor calibration and timing and independent protection and interruption.
Use synchronized load and independent temperature measurements to qualify
warmup, dwell, handoff, overshoot, residual heating and loss-of-feedback
behavior across approved conditions. The simulated traces and host
regressions provide no physical qualification.
