# System architecture

The FLSUN S1 Pro uses a Linux host, a motion mainboard and separate peripheral controllers. Autopsy examined one S1 Pro with factory release **1.0.1.10**. The recovered standard S1 image, the Open Source Edition (OSE), and SWUF provide separate comparison points. Treat each finding as specific to its evidence and revision. [FLSUN S1 Pro component guide](https://wiki.flsun3d.com/en/S1ProIntroductiontotheMainComponent) · [FLSUN S1 Pro specifications](https://flsun3d.com/pages/s1-pro) · [FLSUN published S1 Pro source](https://github.com/Flsun3d/S1-pro/tree/e8d37cff0248566302400d6d08ed9d78870e3a61/klipper)

```text
Touchscreen and web interfaces
           |
Rockchip Linux host · Klipper and Moonraker
           |
Motion mainboard
  ├── STEP/DIR and status ─── Three local tower controllers
  ├── Digital probe event ─── Pressure controller and bed load cells
  ├── Targets and readings ── Two bed heater and thermistor channels
  └── Power-loss input ────── Energy-storage board

Separate factory drybox path
  Touchscreen application · serial telemetry · heater and fan outputs
```

The diagram shows logical interfaces. Actual electrical and mechanical behavior depends on the installed revisions. [Klipper code overview](https://www.klipper3d.org/Code_Overview.html)

## Host, mainboard and boot

The installed archive and its device trees identified a Rockchip **RV1126** host. The captured installation ran 32-bit ARM Linux with factory touchscreen and update services. Klipper's host computes motion and queues commands. The motion mainboard schedules those actions, handles time-sensitive inputs and sends STEP/DIR commands to the external tower drivers. [Klipper host and MCU architecture](https://www.klipper3d.org/Code_Overview.html)

Static inspection of the Pro storage capture found redundant Rockchip loader structures in the eMMC user area. Both dedicated eMMC boot regions were empty in that capture. Normal and recovery boot used distinct Linux images. The first-stage loader selected a storage path, U-Boot applied a further removable-media eligibility check, and Linux selected its root filesystem separately. An intermittent fallback can involve any of those stages, and its cause has not been established. The factory update package overlays part of the installed system, so a complete recovery needs evidence beyond the OTA payload. [U-Boot Rockchip background](https://docs.u-boot.org/en/stable/board/rockchip/rockchip.html) · [Public S1 Pro engineering findings](https://github.com/thetechbenders/swuf/blob/shockwave/stable/docs/SWUF/S1-Pro-Engineering-Findings.md#boot-and-recovery)

### Factory firmware provenance

Comparison of the captured host modules with historical Klipper snapshots supports substantial upstream ancestry around June 2022, followed by vendor changes and partial updates. The comparison did not identify a unique upstream parent. Factory source, software delivered in a specific update, the persisted installed state and firmware on peripheral boards require separate identities. The examined Pro storage and OTA material did not contain a complete attributable implementation of the motion, pressure, tower-driver or dryer controller firmware. [FLSUN published S1 Pro source](https://github.com/Flsun3d/S1-pro/tree/e8d37cff0248566302400d6d08ed9d78870e3a61/klipper) · [Public S1 Pro engineering findings](https://github.com/thetechbenders/swuf/blob/shockwave/stable/docs/SWUF/S1-Pro-Engineering-Findings.md#factory-software-provenance)

## Closed-loop tower motors

FLSUN describes the S1 Pro tower drives as closed loop. Retained Pro configuration and host code establish conventional STEP/DIR and enable signals for the three delta towers, with additional manufacturer-specific calibration and fault signalling. The community **S1** controller drawing shows a local magnetic encoder, phase-current sensing and a controller on each drive. Static analysis of retained S1 reference images supports a local position, velocity and current control cascade. Those references establish a plausible interface boundary for the host. Exact Pro firmware, pulse acceptance, fault timing, feedback bandwidth and any continuous rotor-angle path back to Klipper remain unverified. [FLSUN S1 Pro component guide](https://wiki.flsun3d.com/en/S1ProIntroductiontotheMainComponent) · [Community S1 controller drawing](https://github.com/Guilouz/FLSUN-S1-Open-Source-Edition/blob/b96ab11279dd8211e1be6afec93ff3f638f1aeae/docs/assets/images/closedloop_board_schematic.png)

A change to STEP timing can affect the command seen by a local controller between samples even when the final step count is unchanged. That remains a research question for [McRib](../engineering.md#project-mcrib). [Reflex](../engineering.md#project-reflex) separately investigates closed-loop control and virtual qualification.

## Load cells and probing

Owner inspection identified three load-cell assemblies under the bed on the observed Pro. The normal probe input in the retained installed configuration is a digital contact signal. The host associates that trigger with motion position and uses it for probing. The community S1 energy-storage and load-cell drawing places an HX717 converter and a local STM32 pressure controller upstream of that signal. Analysis of a stock-labelled S1 reference image found an aggregate measurement converted to a threshold-based contact indication. The installed Pro's raw force stream, conversion and filtering details, threshold calibration and total trigger latency remain unverified. [Community S1 load-cell drawing](https://github.com/Guilouz/FLSUN-S1-Open-Source-Edition/blob/b96ab11279dd8211e1be6afec93ff3f638f1aeae/docs/assets/images/ups_board_schematic.png) · [Upstream Klipper load-cell support](https://www.klipper3d.org/Load_Cell.html)

Probe trigger position, manual nozzle reference, saved probe calibration and a run-time G-code offset describe different states. Keep their provenance separate when investigating a first-layer discrepancy. See [Support](../support.md).

## Drybox

Binary-derived findings from the factory Pro application identify serial telemetry carrying temperature, humidity and weight. The factory touchscreen application handles temperature regulation and a timer through dedicated heater and fan output requests. The factory drybox output sits outside the ordinary registered-heater loop, so that host loop alone does not account for it. OSE follows a different route that passes serial telemetry through host files and a registered heater. A newly polled value can still originate from an old sensor sample. [Public S1 Pro engineering findings](https://github.com/thetechbenders/swuf/blob/shockwave/stable/docs/SWUF/S1-Pro-Engineering-Findings.md#drybox) · [Public OSE telemetry producer](https://github.com/Guilouz/Flsun-S1-Open-Source-Edition-Dependencies/blob/05dd6c2bf25aac9099a67b42c10b9100403fe793/system/drying-box-info.sh)

The sensor-controller firmware, measurement freshness, end-to-end fault behavior and independent heater protection remain open. The owner reported that passive telemetry remained available on the investigated machine with its drybox heater disconnected. Drybox heating remains on hold. See [Firmware behavior](../firmware.md) and [Engineering and qualification](../engineering.md).

## Remaining hardware documentation gaps

| Subsystem | Evidence still needed |
| --- | --- |
| Host and mainboard | Revision-matched board identities, installed MCU build provenance, repeatable boot selection and recovery evidence. |
| Tower drives | Matched controller revisions for each tower, encoder ownership, STEP/DIR acceptance, fault/inhibit timing and recovery. |
| Probing | Pressure-board revision and firmware, raw acquisition path, trigger threshold, filtering and timing bounds. |
| Bed and energy storage | Complete OEM power and protection documentation, per-zone protection coverage and verified power-loss behavior. See [Heated bed and power](thermal.md). |
| Drybox | Measurement time and stale-data handling, physical output state on failure and independent protective coverage. |
