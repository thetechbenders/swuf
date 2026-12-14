# McRib M2-B shadow retimer

The shadow retimer is an offline research tool. Its inputs and outputs are
files of numerical fixture records. It has no printer transport, device
configuration, scheduler hook, firmware command encoder, or activation path.
Run it with Python 3.10 or later, Git and a host C compiler on Linux. The
verifier itself has no third-party Python dependencies.

```sh
python3 -B -m scripts.mcrib_shadow suite /tmp/mcrib-fixture-evidence
python3 -B -m unittest discover -s scripts/mcrib_shadow -p 'test_*.py'
```

The suite requires a new output directory. It records the current Git
revision and hashes the native source used by the fixture. For attributable
results, run from a clean checkout. To inspect a particular fixture:

```sh
python3 -B -m scripts.mcrib_shadow capture central /tmp/mcrib-stock.json
python3 -B -m scripts.mcrib_shadow replay /tmp/mcrib-stock.json /tmp/mcrib-stock-result.json
python3 -B -m scripts.mcrib_shadow fixture-profile /tmp/mcrib-stock.json /tmp/mcrib-profile.json --axis A
python3 -B -m scripts.mcrib_shadow replay /tmp/mcrib-stock.json /tmp/mcrib-shadow-result.json --profile /tmp/mcrib-profile.json
```

The replay command accepts an optional `--budget` JSON object with the fields
in [the Budget contract](../../scripts/mcrib_shadow/contracts.py). All limits
are deliberately synthetic. An accepted schedule exits 0. Rejection exits 2
and writes a reason and the selected stock digest when stock was verified.
Malformed input that cannot be replayed is reported to standard error. Output
files use exclusive creation.

## Native trace and compression

```mermaid
flowchart LR
  S[Synthetic trajectory] --> T[Stock trapq and delta / extrusion helpers]
  T --> F[Stock itersolve plus pending reversal and compression]
  F --> R[Finalized signed stock trace]
  R --> P[Optional per-tower phase shift]
  P --> C[Stock C compression of frozen signed edges]
  C --> D[Independent run decoder]
  D --> V[Shared timing, delta and extrusion verification]
  R --> V
  V --> O[Select whole candidate or verified stock]
  D --> M[Separate hypothetical receiver study]
```

The harness compiles unchanged SWUF C helper files into a temporary local
library. It initializes actual trap queues with synthetic stop-to-stop
segments and exercises the stock iterative solver, inverse delta kinematics,
extrusion helper, compression and numeric history. It links no serial queue,
steppersync or hardware interface. The FLSUN geometry is attributable to the
retained vendor S1 Pro 1.0.1.10 configuration with a declared 200 full-step
assumption. It is distinct from an installed configuration readback. Extrusion
and active pressure advance use synthetic inputs.

Every trace includes the nominal Cartesian path and native tower projection,
operation boundaries, signed A/B/C/E events, terminal counts, direction
changes, compressed run records and a shared synthetic MCU clock. The
decoder expands each run from its first tick and recurrence
`interval[n + 1] = interval[n] + add`, then verifies the last clock and the
start count. It reconciles with captured edges, counts and transitions
before processing any profile. Disabled mode selects that exact stock
trace. Independent replay also fits finalized stock at zero allowed error
and checks every signed edge and represented tick.

Near reversals, the native pending-edge filter can cancel a short direction
pair. The suite reproduces a zero-edge versus two-edge outcome across that
boundary while net displacement stays zero. Candidate fitting commits
already-finalized edges, so the compressor never reconsiders that stock
decision. The resulting numeric histories are independently decoded. A
requested schedule that passes spacing can fail represented spacing. This
counterexample is retained in the suite evidence.

## Profile and timebase

A profile explicitly binds to a hashed trace, phase epoch, machine, motor,
step distance, model version and calibration version. It carries a payload
SHA-256, provenance, declared synthetic validity, direction convention, a
synthetic count-origin and phase index, steps per electrical cycle,
speed and XYZ domain, and separate positive and negative harmonic terms.
Amplitude is in commanded steps, phase in radians, speed in mm/s and
position in mm. The profile is unavailable across unrelated trace epochs,
including a rollover fixture with otherwise identical relative motion.
A checksum establishes content identity rather than authentication.

For each interior edge the implementation advances the signed command count,
wraps its phase into the profile's electrical cycle, evaluates the harmonic
sum and converts the spatial perturbation to time with the local nominal
edge period. It rounds to a clock tick. It anchors the first and last edges,
guards reversal neighbors, fades in above the minimum speed and rejects
corrections outside the declared domain or above the shift budget. An
unwrapped timestamp is resolved from its 32-bit clock residue only within
the declared half-range epoch. Command index provides a reproducible phase
coordinate for this fixture. Rotor phase and rotor alignment remain unknown.

## Shared acceptance

The verifier checks the whole common horizon before selection. It checks
signed sequence, endpoint samples, operation-boundary counts, monotonicity,
simulated lead time, spacing and logical DIR feasibility, clock identity,
fit error and compressed run growth. DIR feasibility reflects the existence
of a fixture timing window. Electrical STEP/DIR edges and actual MCU queue
capacity are unmeasured. A rejection never selects corrected edges from
another channel in the failed horizon.

Equal-time forward delta analysis examines the union of represented event
times and performs time-weighted Cartesian integration between events. It
measures peak and RMS discrepancy, direction-specific and along-/cross-path
discrepancy, transient tower skew and terminal position. It compares
stock and shadow tower counts and Cartesian position at every unchanged
extruder edge, including exact timestamp coincidences. It also reports
kinematic conditioning. These quantities represent commanded geometry.

The receiver study separates motor-order residual from global position RMS.
Its ideal and hypothetical servo paths sweep rate, feedback delay and filter
choices. A separate count-snapshot study applies the retained S1 reference
count-difference/filter mechanism to stock and candidate signed edges while
varying relative clock and sample-bucket phase. Parameters do not identify
the installed S1 Pro controller. In a synthetic delayed case motor-order
residual increases even while global RMS falls.

The regression controls exercise phase wrapping and staleness, mean and
transient error, near-zero speed and reversals, timestamp quantization and
rollover, missing channels and boundaries, compression budgets, late
callbacks, and deterministic horizon rejection. See the executable suite
for machine-readable per-case outcomes.

## Provenance and progression

The research Python implementation is original and distributed under
GNU GPL v3 alongside the existing SWUF native helpers, whose notices are
retained. It uses no Snapmaker calibration handler, proprietary binary
code, or calibration coefficients. The native fixture does not exercise
live lookahead, multi-MCU clock synchronization, production queue reserve,
restart, homing or fault response. Pressure advance is active in the native
extruder helper fixtures, with no installed settings claim.

An offline successor can investigate representability under tighter
compression and queue budgets and verify reproducible receiver-sensitive
counterexamples across phase and speed. Bench validation would require
separate authorization and measured receiver timing, rotor phase, servo
response, lifecycle behavior and physical safeguards before any integration
decision.
