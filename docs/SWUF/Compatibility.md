# SWUF compatibility

SWUF investigates the FLSUN S1 and S1 Pro. Its public source descends from [Guilouz's FLSUN Klipper fork](https://github.com/Guilouz/Klipper-Flsun-S1) and inherits integration work from the [FLSUN S1 Open Source Edition](https://guilouz.github.io/FLSUN-S1-Open-Source-Edition/home.html). OSE installation guidance applies to that project. The documented SWUF on-device result is a single cold startup on one S1 Pro.

| Profile | Evidence |
| --- | --- |
| S1 Pro with OSE-derived integration | One supervised cold startup on an SD-booted ARMv7 environment with Linux `6.1.99flsun`, and the existing MCU firmware, Moonraker and KlipperScreen. |
| FLSUN S1 | Included in project scope. On-device acceptance is unreported. |
| Other models and hardware revisions | Compatibility and acceptance are unestablished. |

The observed Klipper environment used Jinja2 2.11.3, MarkupSafe 1.1.1, greenlet 3.1.1, CFFI 1.17.1, pyserial 3.4 and pycparser 2.22. The isolated native ARM fixture used the same library versions on a separate hardware and kernel profile.

## User-visible behavior changes

- Nonzero `M109` and `SET_HEATER_TEMPERATURE WAIT=1` use `[heaters] heater_wait_timeout`; `TEMPERATURE_WAIT` uses `[heaters] sensor_wait_timeout`. Both default to 900 seconds, with finite positive settings up to 3600 seconds. A failed heater wait clears its target only while it still owns that target; `TEMPERATURE_WAIT` observes temperature and does not set or clear heater targets.
- Temperature waits require finite readings with a known origin no more than seven seconds old. Polled userspace `temperature_host` files cannot establish measurement time; cached BMP388/BME680 reports without a new valid temperature conversion cannot satisfy a wait. Combined sensors require valid origins for every constituent. Ordinary sensor reporting and control callbacks remain active.
- FLSUN `M190` retains its separate `[heater_bed] m190_wait_timeout` (900 seconds by default, finite positive values up to 3600 seconds). These are host-command deadlines, not independent physical cutoff guarantees.

Previously unbounded waits may now fail. Review third-party macros and slicer commands that rely on indefinite waiting or unsupported sensor provenance. See [heater configuration](../Config_Reference.md#heaters) and [G-code commands](../G-Codes.md#temperature_wait).

For the exact commit, tree and evidence limits, see [Validation](Validation.md). The public [FLSUN config templates](../../config/FLSUN%20S1) show the matched host configuration. They do not include a printer's local calibration, saved state and overrides. Upstream installation references describe their respective upstream projects. SWUF provides no general deployment or printing recommendation.

## Primary blower cooldown

Keep the host source and [FLSUN macro template](../../config/FLSUN%20S1/Configurations/macros.cfg)
matched when evaluating this behavior or a recovery baseline. End and cancel
request primary blower demand S128 for 60 seconds. Normal job start cancels a
prior cooldown and requests primary blower off. Power-loss recovery cancels
the cooldown while preserving the restored primary demand. Chamber fan
control follows a separate path.

The matched macro revision relies on `_FLSUN_FAN_COOLDOWN` and
`_FLSUN_CANCEL_FAN_COOLDOWN` supplied by the host. The old delayed
`WAIT_COOLING` path was removed. An older host can fail when the new macros
call the missing commands, and older macros on a new host can retain the
delayed-zero behavior. Local macros, slicer instructions and UI hooks can
also reference the old delay. The public templates omit machine-specific
includes, calibration and saved state. Host unit coverage addresses command
ordering and ownership. General deployment and recovery remain unqualified.
