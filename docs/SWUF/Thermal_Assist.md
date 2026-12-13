# Thermal Assist

Thermal Assist is an experimental Klipper extension for explicitly requested
warmup assistance where two bed heaters are thermally coupled. The supervisor
models a short-lived auxiliary request and a one-way handoff to primary-only
operation. M0 supplies the supervisory state machine. M1 adds inert replay
against SWUF heater and lifecycle contracts, plus a two-node model fit to
retained characterization. The loadable Klipper extension exposes status
and validates identities. It has no live assist command, telemetry polling,
heater output or automatic admission.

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
Enabling this section makes the status object available in `IDLE` after
initialization, with no admitted request and no policy configured. The extension defines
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

The loadable Klipper adapter observes shutdown, restart and disconnect
solely for status. It has no live request to cancel and installs no G-code,
heater verification, PID, wait or recovery hooks.

## M1 replay adapter

The replay adapter is instantiated only by offline fixtures. It has no
Klipper loader and calls no heater write method. An explicitly selected
primary command and a zero auxiliary target are observed through actual
SWUF heater objects. Within one replay coordinator, acquisition verifies
both targets, generations and heater admission flags and creates one opaque
request token while holding the heater locks in a consistent order. Token identity is
instance-local. A copied identifier or a token from a prior instance is
insufficient for authorization.

Each tick first checks both target generations. It releases the heater
locks before reading the temperature-wait samples and evaluating policy, then
checks both generations again before publishing simulated demand. Pending
effects must pass `allows_demand` at consumption, which checks the token,
both generations and the oldest valid contributing sample. An out-of-order
tick has no authority to publish a new effect. A status query masks revoked
demand without advancing state. It provides observability independently of
the authorization check.

Handoff atomically removes simulated demand. Release clears only the
matching shadow lease and preserves actual heater targets. Ordinary writes
to either target invalidate the lease even when the numeric value is
unchanged. A nonzero auxiliary target prevents a new acquisition. The
adapter uses SWUF's wait-sample provenance and each heater's estimated
print-time clock to map the oldest valid source time into the replay clock.
The existing FLSUN-specific command and wait semantics stay in their source
modules.

## Lifecycle interactions

| Existing route | Executed in M1 fixtures | Remaining production integration |
| --- | --- | --- |
| Primary-only and combined `M140` | Real dispatcher, FLSUN macro, heater objects and target setters. Existing full-bed requests deny acquisition and can supersede an active replay. | Use atomic per-request arbitration across all writers, including macro-internal commands. |
| Target replacement and wait cleanup | Real same-value writes revoke the replay. A real bounded `SET_HEATER_TEMPERATURE ... WAIT=1` clears its matching generation and preserves a newer writer. The real failed `M190` path issues authoritative global off. | Preserve these distinct wait contracts. Replay never runs target cleanup. |
| `TURN_OFF_HEATERS`, print cancellation and power loss | Real global off and FLSUN off-first command entry points. Generation changes fence the next tick or demand check. Stop/recovery continuations are inert fixtures; no recovery state restores assist. | Propagate authoritative reasons when available and ensure all recovery/startup paths start empty. The generation fence alone identifies replacement, not the exact command that caused it. |
| `idle_timeout:idle` | Real timeout handler, `M140 S0`, and the emitted idle event cancel during both assistance and handoff. Delayed ticks and release cannot revive demand or clear a newer request. | Keep the existing idle timer authoritative. Thermal-aware idle timeout is a separate future feature. |
| Emergency stop and heater verification | Real `M112` and verifier fault paths dispatch Klipper shutdown; replay stops and invalidates its token. | Preserve both software and MCU protection and qualify delivery when the host or sensor path fails. |
| Sensor validity and freshness | Missing, non-finite, future, stale and invalid derived samples fault through the existing wait-sample helpers. A queued demand expires at the same freshness boundary. | Qualify source timestamps, clock alignment, combined-sensor provenance and coherent reader/writer sequencing on the target. |
| Restart and disconnect | Real restart event stops the fixture adapter. Host shutdown/disconnect hooks stop it. A fresh instance cannot consume the old token. | Qualify abrupt process death, MCU loss and lost communication where callbacks may never run. |

Software off commands and zero reported duty describe commanded state.
Independent interruption of electrical load requires physical evidence.

## Policy and status interfaces

An offline policy supplies a stable `name` and an `evaluate(snapshot)`
method returning `Decision.ASSIST`, `Decision.HANDOFF`, or a
`PolicyDecision` with one of those decisions and an explanatory rationale. The immutable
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
`production_actuation_available` and `stop_reason`. M1 adds `request_id`, `ownership_generation`,
`cancellation_source`, `last_valid_observation`, and `handoff_rationale`.
The live status-only extension leaves request and sample fields empty.
The transition clock
is host monotonic seconds. Null indicates unavailable or inapplicable data.
The native adapter exposes no input validity or observed ordinary workflow
because it provides no telemetry source. Standard Klipper object query
and subscription are the intended client surfaces for Moonraker and
Klipipe/PHASEGLASS. The extension requires none of those clients and changes none of them.

The adapter uses Klipper's module loader, reactor clock, heater lookup, event
registration and status interfaces. The state machine imports only Python's
standard library and knows no SWUF or FLSUN names. A future upstream port
would need a heater ownership and freshness adapter appropriate to that
Klipper version. Upstream runtime qualification is outside M0.

## Offline thermal model and policy comparison

The analysis script replays the two verified 60 °C captures from their
separate measured starting states. It merges partial status frames, uses
native event time, collapses equal timestamps and rejects gaps larger than
two seconds. Temperatures are interpolated to a one-second grid and PWM
commands are time-integrated as held fractions. It uses the warmup, holds
and cooldown within each retained window. The 90 °C local capture confirms
the reported idle event timing but lacks a completed verified evidence
package, so it is excluded from fitting.

For region `i`, the model includes four effective terms. The second region
uses the same form with the indices reversed.

```text
dTi/dt = gi * filtered_ui + ki * (Tj - Ti)
         - li * (Ti - ambient) - qi * (Ti - ambient) * abs(Ti - ambient) / 40
```

`ui` is commanded PWM fraction. The lag is a first-order filter on demand,
profiled at 0, 8 and 20 seconds. Relative temperatures retain plate heat
after demand stops, even for zero input lag. Nonnegative least squares fits
time-integrated terms over 12- and 24-second windows. Ambient values of
22, 25 and 28 °C are sensitivity assumptions. The fit uses both runs and
scores forward replay with equal weight per run. This is an in-sample
replay check. The two node fits identify effective gains and directional thermal
exchange within the assumed model. Wattage, absolute thermal capacity,
conductance, electrical efficiency, sensor lag and ambient are separately
unidentified. Loss curvature and the filtered-input lag can trade off
against other parameters. A fit at the ambient and lag grid boundaries
does not establish those physical values. Reported PWM describes software
command only.

Three policies share a simple fixture regulator and a common normalized
auxiliary demand: fixed threshold, rate-aware extrapolation, and
model-informed prediction of the primary peak with auxiliary demand off.
The predictive policy uses the single nominal fit while each plant
variant can deviate. The comparison spans 18 joint fits and two synthetic
coupling perturbations, starting from both observed heat-on conditions and
a synthetic warmer auxiliary. It reports first exact target crossing,
peak, overshoot, time to durable entry into a ±0.5 °C band, assist duration, maximum
rise in the 120 seconds after handoff, and each zone's integrated commanded
fraction. The post-handoff rise includes ongoing primary regulation. The
two demand integrals have units of fraction-seconds, with no conversion
to energy.

Nominal cold-start simulation, using the B-02R heat-on temperatures:

| Policy | First 60 °C (s) | Peak (°C) | Overshoot (°C) | Settles (s) | Assist (s) | Post-handoff rise (°C) | Primary / auxiliary (fraction-s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Primary only | 526 | 60.445 | 0.445 | 462 | 0 | — | 881.4 / 0 |
| Threshold | 678 | 60.033 | 0.033 | 375 | 245 | 1.43 | 764.9 / 159.3 |
| Rate-aware | 592 | 60.081 | 0.081 | 396 | 224 | 2.02 | 775.3 / 145.6 |
| Predictive | 862 | 60.008 | 0.008 | 344 | 260 | 1.08 | 757.5 / 169.0 |

The assist policies settled earlier in this fixture but crossed the exact
target later. A weak-coupling predictive case entered the settling band
without crossing 60 °C in the simulation horizon. Exact crossing is
sensitive to small overshoot. These comparisons support testing different
handoff criteria. They establish no production settings or physical benefit.

Run the M1 fit from the SWUF checkout with NumPy installed in the analysis
environment. The retained input files are provided separately.

```sh
PYTHONPATH=. python3 scripts/thermal_assist_model.py \
  --inner-only /path/to/B-02R.jsonl \
  --combined /path/to/B-03.1.jsonl \
  --output /path/to/offline-results
```

NumPy is used only for the offline fit. The supervisor, adapter and policy
replay have no new mandatory dependencies. The script writes hashes, fit
diagnostics, profiles and policy metrics to `thermal-model.json` and
selected trajectories to `policy-traces.csv`.

## Verification and remaining work

The standard-library supervisor suite and inert profile/trace regressions
cover state, policy and reporting behavior. The replay suite uses the
existing SWUF host command fixtures and covers atomic generation checks,
unsupported or invalid demand, cancellation, stale tokens and queued
effects, handoff, preserved ordinary target writers, and actual idle,
emergency, global-off and bounded-wait paths. Run the complete existing
SWUF host suite in a Klipper test environment with its regular dependencies.

M2 should experimentally validate the transport and arbitration contract
where actual targets would be written, with a single authoritative lease
owner, atomic compare-and-write and conditional release, explicit off
priority, snapshot coherence across sensors and bounded effect lifetime
under scheduling and transport delays. Use inert fault replay and an
independent review before considering a live actuator. The M1 replay
does not convert its boolean demand into a target, duty, command or API
request.

Before live work, obtain separate authorization and identify actual
heater load, supply and relay margins, sensor calibration and timing,
and independent protective interruption. Qualify warmup, dwell, handoff,
overshoot, residual heating and loss of feedback using synchronized load
and independent temperature measurements. Establish abort, recovery and
rollback criteria. The M1 fit and host fixtures provide no hardware
acceptance or authority to change the heating holds.
