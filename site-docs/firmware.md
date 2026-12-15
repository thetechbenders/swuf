# Firmware behavior

SWUF inherits Klipper's host-driven architecture through the Guilouz FLSUN fork. Most SWUF changes are in the host and its paired FLSUN macro templates. The host handles requests, command deadlines and sensor state. Microcontrollers execute scheduled work, and separate peripheral electronics act on the resulting outputs. One S1 Pro reached Ready with the existing MCU firmware during supervised cold startup. See [Compatibility and recovery](compatibility.md) for the limits of that observation. [Klipper features](https://www.klipper3d.org/Features.html) · [SWUF architecture source](https://github.com/thetechbenders/swuf/blob/shockwave/stable/docs/SWUF/Architecture.md)

!!! warning "Qualification scope"
    Heated printing and drybox heating remain on hold for the observed system. A host state change, command deadline or zero requested duty records software behavior. Establishing when power stops requires independent physical evidence.

## Temperature waits

SWUF bounds the time a host command can wait for a heater or sensor. The numeric settings below are the implemented interface on the accepted source baseline. They are host-command deadlines. [SWUF temperature changes](https://github.com/thetechbenders/swuf/pull/14) · [SWUF G-code reference](https://github.com/thetechbenders/swuf/blob/shockwave/stable/docs/G-Codes.md#temperature_wait)

| Command or path | Deadline setting | Target and failure behavior |
| --- | --- | --- |
| Nonzero `M109` and `SET_HEATER_TEMPERATURE WAIT=1` | `[heaters] heater_wait_timeout` | A failed heater wait clears its target only while the wait still owns it. |
| `TEMPERATURE_WAIT` | `[heaters] sensor_wait_timeout` | Observes the specified sensor and leaves heater targets as they are. |
| Coordinated FLSUN `M190` | `[heater_bed] m190_wait_timeout` | Has a separate deadline and turns off heaters when the coordinated wait aborts. |

All three deadlines default to 900 seconds and accept finite positive values up to 3,600 seconds. A reading used to satisfy a wait needs a finite value and a known measurement origin within seven seconds. Supported kernel thermal and hwmon paths used by `temperature_host` can supply measurement-time provenance. Polling a userspace file only dates the file read. It cannot establish when the measurement was taken or satisfy `TEMPERATURE_WAIT`. Cached BMP388 or BME680 values require a fresh temperature conversion to satisfy a wait. Each constituent of a combined sensor needs valid provenance. The ordinary reporting and control callbacks remain active. [SWUF temperature-wait source](https://github.com/thetechbenders/swuf/blob/shockwave/stable/klippy/extras/temperature_wait.py) · [SWUF Config Reference](https://github.com/thetechbenders/swuf/blob/shockwave/stable/docs/Config_Reference.md#heaters) · [Klipper G-code reference](https://www.klipper3d.org/G-Codes.html)

Higher bed targets from a cold start can approach or exceed the default 900-second heater-wait deadline. In one [inner-only 90 °C characterization run](engineering.md#thermal-characterization), the inner zone reached target in about 906 seconds. Coordinated two-zone heating at 90 °C has yet to be characterized. Both `heater_wait_timeout` and `m190_wait_timeout` are configurable up to 3,600 seconds.

## Shutdown and recovery

The matched FLSUN bed macro clears both zone targets in the implicit zero-target case. FLSUN cancellation and power-loss entry points request heater off before later continuation work. The coordinated bed wait and workflows that own individual heater targets have different cleanup scopes. Keep the host revision and paired macros together when evaluating these behaviors. [Dual-zone bed off change](https://github.com/thetechbenders/swuf/pull/2) · [Shutdown sequencing change](https://github.com/thetechbenders/swuf/pull/3) · [Coordinated wait failure change](https://github.com/thetechbenders/swuf/pull/7)

Downstream power-loss hooks exist in the inherited FLSUN code. SWUF persistence experiments are held pending timing, storage and recovery evidence. An offline rollback preparation or cold startup does not establish end-to-end power-loss recovery. [Interrupted-write draft](https://github.com/thetechbenders/swuf/pull/4) · [Grouped-checkpoint draft](https://github.com/thetechbenders/swuf/pull/6) · [Asynchronous recovery research](https://github.com/thetechbenders/swuf/pull/8)

## Blower cooldown and diagnostics

The primary blower cooldown runs under the Klipper host with its corresponding macro templates. It fences stale cooldown at a new print and preserves the fan demand restored by the power-loss recovery path. Managed Klipper logs have bounded size and retention. For diagnosis, record which source and configuration revisions were active, then align temperatures, targets, commanded duty, state transitions and log events by time. The sample timestamp and source matter when comparing telemetry. See [Support](support.md) for the information to include in a report. [Blower cooldown change](https://github.com/thetechbenders/swuf/pull/12) · [Managed logging change](https://github.com/thetechbenders/swuf/pull/1)

## Experimental features

| Feature | Current status | Evidence boundary |
| --- | --- | --- |
| Thermal Assist | Open draft, with a non-actuating supervisor and inert lifecycle replay of actual SWUF command handlers | A coupled model uses recorded 60 °C experiments. The draft evaluates shadow demand and request ownership. A production actuator path and physical qualification are pending. [Thermal Assist draft](https://github.com/thetechbenders/swuf/pull/18) |
| Thermal-aware idle timeout | Proposed | The existing idle timeout remains time based. The research question is how to make explicit thermal lifecycle state and safe expiry work together. [Klipper idle timeout](https://www.klipper3d.org/Config_Reference.html#idle_timeout) |
| Motor Harmonic Compensation | Open draft, with a file-only STEP timing retimer and verifier | Actual SWUF motion compression is exercised offline. Receiver response, queue reserve, electrical timing and hardware qualification remain open. [McRib draft](https://github.com/thetechbenders/swuf/pull/19) |
| Power-loss persistence and recovery | Held drafts and separate offline research | Existing FLSUN hooks and source experiments have distinct evidence. Physical recovery and durable writes across interrupted power remain open. [Persistence drafts and gates](engineering.md#roadmap) |

Draft functionality is outside the stable branch. See [Engineering and qualification](engineering.md) for the experimental observations and outstanding work.
