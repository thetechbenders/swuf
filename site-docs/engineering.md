# Engineering and qualification

SWUF's engineering work tracks both what a source change does and how far the evidence carries onto a printer. Current published source includes bounded waits, heater-admission and cancellation changes, blower cooldown and bounded logs. The project has no public release or general installation recommendation. See [Firmware behavior](firmware.md) for the implemented contracts. [Development changelog](https://github.com/thetechbenders/swuf/blob/shockwave/stable/CHANGELOG.md)

## Evidence and qualification

| Evidence type | What the record establishes |
| --- | --- |
| Manufacturer documentation | Published product or component specifications. Confirm the exact part and hardware revision before applying them to an installed system. |
| Owner observation or measurement | A specific inspection or run with the observed instruments and conditions. Retain those limits when comparing machines or runs. |
| Retained source analysis | Behavior visible in an identified source or configuration snapshot. Active configuration and execution are separate checks. |
| Binary-derived finding | A property recovered from an identified image, such as an image layout or an observable control path. It applies to that artifact and its examined scope. |
| Conditional calculation or simulation | A result under stated assumptions. This includes estimated electrical loads, coupled thermal models and hypothetical motor feedback. |
| Offline qualification | Evidence from host tests, native library execution or a representative fixture. Code review, independent verification and actual hardware qualification remain separate gates. |
| Supervised physical observation | Evidence for an exact configuration, machine, operation and test boundary. One startup or thermal trace has narrow applicability. |
| Unresolved hypothesis | A possible explanation that needs discriminating evidence. Record conflicting evidence and preserve the uncertainty. |

The accepted development source passed 167 host tests in each order on the documented x86-64 and separate ARM profiles. A supervised cold startup on one S1 Pro matched the software and active configuration and reached Ready without observed unintended heat or motion. That milestone covers startup. Heated printing and drybox heating remain on hold, and independent cutoff timing, full production recovery and broader model acceptance remain open. [Exact validation record](https://github.com/thetechbenders/swuf/blob/shockwave/stable/docs/SWUF/Validation.md)

## Thermal characterization

Controlled single-machine observations used separate inner and outer targets. Interpreting them requires the starting temperature, sensor location, command timing and observation window. Starting temperatures are firmware-reported readings at the start of each zone's active interval, or at the inner-zone start for the unheated outer zone. Peaks and elapsed times are rounded.

| Observed experiment | Requested inner / outer | Start inner / outer | Observed inner / outer peak | Time to reach each active target |
| --- | --- | --- | --- | --- |
| Inner-only run | 60 / 0 °C | 25.22 / 25.08 °C | 60.8 / 53.3 °C | 280 s inner |
| Combined run | 60 / 60 °C | 31.82 / 32.38 °C | 61.4 / 61.1 °C | 166 s inner, 253 s outer |
| Inner-only run | 90 / 0 °C | 24.36 / 24.60 °C | 90.5 / 76.1 °C | 906 s inner |

The outer zone warmed during both inner-only runs while its commanded duty stayed at zero. That pattern is consistent with substantial thermal coupling. The runs used different starting temperatures and heater configurations. These observations do not establish comparative heating speed or efficiency, or a physical heating-speed improvement from Thermal Assist. The 90 °C run exceeded its 300-second diagnostic time-to-target criterion and continued under an owner-approved protocol deviation. The ordinary idle timeout likely ended the active interval. The configured duration matched the time to the observed idle-state transition and target clear, while the independent command audit needed to prove attribution was unavailable.

These captures describe thermistor readings. Surface measurements depend on instrument placement and method. Commanded duty is a host-side report. Actual current, independent protection effectiveness, uniformity and operating limits require separate evidence. The [heated-bed reference](hardware/thermal.md) describes the hardware interpretation.

## Research projects

### Project Autopsy

Autopsy compares the retained factory image, manufacturer material, public source and physical observations for one S1 Pro. It traced the stock boot layers, separate two-zone bed and power signals, drybox-specific control, peripheral motor interfaces and digital probe path. Stock factory software, the Open Source Edition and SWUF are separate evidence populations. The installed source lineage, power-domain coverage, motor control internals, force-processing behavior and full recovery path retain gaps. [Public S1 Pro engineering findings](https://github.com/thetechbenders/swuf/blob/shockwave/stable/docs/SWUF/S1-Pro-Engineering-Findings.md) · [Manufacturer-published S1 Pro source](https://github.com/Flsun3d/S1-pro)

### Project Reflex

Reflex develops separate research infrastructure for closed-loop motor control. Deterministic virtual scenarios exercise controller behavior and include command timing, data-validity and fault controls. The encoder-capture and commit work uses synthetic acquisition and expiry checks. Physical routing, real controller timing, firmware recovery and calibration are open. See [Hardware reference](hardware/index.md) for the distinction between the host's motor command path and the installed peripheral controller.

### Project McRib

McRib studies motor harmonic compensation across the controller and host boundaries. The SWUF shadow retimer replays native signed STEP sequences, applies candidate timing perturbations to an offline copy, independently decodes compressed output and checks the whole motion horizon against the stock trace. It checks time-aligned position and extrusion as well as terminal position. Native reversal and compression counterexamples show why requested timing and the final represented schedule both matter. A hypothetical servo model also demonstrates that motor-order error can increase while aggregate vibration falls. Work remains isolated from printer transport and stable SWUF operation. [Offline shadow-retimer draft](https://github.com/thetechbenders/swuf/pull/19)

## Roadmap

| Area | Current evidence and remaining work |
| --- | --- |
| Thermal characterization | One S1 Pro observed in single- and combined-zone experiments. Establish physical cutoff timing, independent protection and broader thermal acceptance separately. |
| Thermal Assist | Non-actuating M0/M1 draft with inert lifecycle replay and a coupled model. Independent review and separately qualified actuation remain outstanding. [Open draft](https://github.com/thetechbenders/swuf/pull/18) |
| Thermal-aware idle timeout | Proposed investigation of explicit thermal lifecycle state and normal idle expiry. Current time-based expiry remains in place. |
| Motor Harmonic Compensation | Offline host-side retiming draft and separate controller research. Evaluate compression and continuous-horizon constraints, receiver sensitivity and hardware evidence before production work. [Open draft](https://github.com/thetechbenders/swuf/pull/19) |
| Maintenance | Drybox measurement time, validity and stale-data handling remain unresolved. Combined-sensor cadence and freshness on target and remaining temperature-wait qualification are open. [Current source roadmap](https://github.com/thetechbenders/swuf/blob/shockwave/stable/docs/SWUF/Roadmap.md) |
| Compatibility and recovery | S1 is in investigation scope with no on-device acceptance reported. Further S1 Pro revisions, production recovery, independent cutoff and physical power-loss behavior remain open. [Compatibility and recovery](compatibility.md) |
| Documentation | Version-controlled public documentation can be rendered locally. Publication and its approval are separate milestones. [Contributing](contribute.md) |
