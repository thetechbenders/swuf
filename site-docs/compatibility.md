# Compatibility and recovery

| Profile | Available evidence |
| --- | --- |
| FLSUN S1 Pro with OSE-derived integration | One supervised cold startup on the exact evaluated host source and active configuration. Existing MCU firmware, Moonraker, KlipperScreen, mesh and saved state were retained. |
| FLSUN S1 | Within development scope. On-device acceptance remains unestablished. |
| Other variants, board revisions, boot images and component combinations | Compatibility is unestablished. A model name alone is insufficient to identify a tested profile. |

The source branch `shockwave/stable` is the accepted development line. The
cold-start result is tied to the historical firmware/configuration milestone
at [commit `211be03`](https://github.com/thetechbenders/swuf/commit/211be039600c0cb7209012456d953ffc177f65b8).
The acceptance record documents the host, configuration and readiness checks.
[Source and validation record](https://github.com/thetechbenders/swuf/blob/shockwave/stable/docs/SWUF/Validation.md)

## Installation status

!!! warning "Public installation is unqualified"
    This repository does not provide a general installation or deployment
    procedure. Upstream Klipper and historical Open Source Edition (OSE)
    installation material applies to those projects and their own targets.

SWUF's inherited FLSUN templates contain examples and integration defaults.
An active printer profile also depends on its MCU identity, host environment,
configuration includes, local calibration and saved state. The inherited
Moonraker example includes OSE-related update origins. Those values describe
the template's history and must not be treated as a SWUF release/update channel.

## Recovery boundaries

A recovery assessment needs the exact host source, full active configuration
and include graph, mesh/calibration and saved state, and a known-good matched
baseline. Source and macros share command contracts, including the FLSUN
shutdown and [primary blower cooldown path](firmware.md#blower-cooldown-and-diagnostics).
Mixing their revisions can leave stale macro references or missing host
commands. Production restore, target timing and independently verified
cutoff and power-loss behavior remain open.

If a machine fails to start after a change, preserve its logs and current
state for diagnosis before considering any recovery. For a report checklist
and common symptom categories, see [support](support.md). For evidence
categories and pending qualification, see [engineering and roadmap](engineering.md).
