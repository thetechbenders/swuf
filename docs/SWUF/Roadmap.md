# SWUF roadmap

[shockwave/stable](https://github.com/thetechbenders/swuf/tree/shockwave/stable)
contains accepted development source. The documented S1 Pro cold startup
applies to the historical runtime baseline and its matched configuration.
See [validation](Validation.md) and the [development changelog](../../CHANGELOG.md).

| Workstream | Public status and next evidence |
| --- | --- |
| Thermal characterization | Single-machine inner-only and combined-zone observations at 60 °C and inner-only observations at 90 °C. Independent cutoff, power behavior and repeatability remain open. |
| Thermal Assist | [Draft PR #18](https://github.com/thetechbenders/swuf/pull/18) contains a non-actuating offline prototype. Installation and live heater control are outside that evidence. |
| Thermal-aware idle timeout | Proposed work on explicit heater ownership, deadlines and residual heat. Existing command waits and inherited idle behavior are distinct. |
| Motor Harmonic Compensation | [Draft PR #19](https://github.com/thetechbenders/swuf/pull/19) measures the offline effect of proposed retiming on represented stock schedules. Receiver compatibility and physical motion quality remain unresolved. |
| Persistence and recovery | [PR #4](https://github.com/thetechbenders/swuf/pull/4) and [PR #6](https://github.com/thetechbenders/swuf/pull/6) remain held pending timing and recovery evidence. [PR #8](https://github.com/thetechbenders/swuf/pull/8) is separate research. |
| Maintenance | Drybox measurement validity and stale-data handling, combined-sensor target cadence, and remaining temperature-wait target qualification are open. |
| Documentation | Build and validate the public SWUF site locally. Publication has a separate approval gate. |
| Hardware compatibility | Broader S1/S1 Pro profiles, board revisions, boot/recovery and protection require independent evidence. |

## Thermal Assist

[Thermal Assist](Thermal_Assist.md) has a default-disabled Klipper status extension, an inert M1 replay of SWUF ownership and lifecycle contracts, and offline comparisons fitted to retained bed telemetry. M2 requires qualification of the target-write contract before any separately authorized physical work. Thermal-aware idle timeout remains a separate future feature. The current idle timeout remains authoritative.

## Qualification gates

| Gate | Status |
| --- | --- |
| Target timing and independent cutoff | Open. Storage latency, host/MCU queue reserve, and physical de-energization margins are outstanding. |
| Applicability and recovery | Partial. A scoped offline rollback set and one cold startup are documented. Full production restore and target metadata acceptance remain open. |
| Physical power-loss behavior | Open. |
| Native source qualification | Passed for the documented isolated ARM profile and exact evaluated source. |
| Physical thermal qualification | Open. Heated printing and drybox heating remain on hold for the evaluated profile. |
| Production recovery | Open. |
| Hosted CI | No hosted run covers the source-only integration. |

See the [engineering site source](../../site-docs/engineering.md) for evidence
categories, thermal observations, and the relationship between SWUF research
projects.
