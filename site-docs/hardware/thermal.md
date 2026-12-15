# Heated bed and power

FLSUN describes an independently commanded inner disc and outer ring on a shared plate. The nominal inner diameter is 220 mm, with the outer zone extending to a 320 mm diameter. Retained factory Pro configuration shows a separate control channel and thermistor input for each zone, with a nominal 100 kΩ sensor model and a beta of 3,950 K. Each has its own PID loop. Heat still travels through the shared assembly. [FLSUN S1 Pro component guide](https://wiki.flsun3d.com/en/S1ProIntroductiontotheMainComponent) · [FLSUN S1 Pro specifications](https://flsun3d.com/pages/s1-pro) · [FLSUN published S1 Pro source](https://github.com/Flsun3d/S1-pro/tree/e8d37cff0248566302400d6d08ed9d78870e3a61/klipper)

!!! warning "Qualification limits"
    Heated printing and drybox heating remain on hold. The reported temperatures, software targets and component markings describe the evidence from one machine. System-level cutoff effectiveness, operating limits and fault performance remain unverified.

## Mapping on the observed unit

| Zone | SWUF telemetry on the observed machine | Owner-observed switching and sensor IDs |
| --- | --- | --- |
| Inner disc | `heater_bed` | Solid-state relay channel B and thermistor P2 |
| Outer ring | `heater_generic heater_bed_2` | Solid-state relay channel A and thermistor P3 |

The owner identified a TYRSHI dual-channel solid-state relay assembly. The channel and sensor designations above describe the observed configuration and are revision dependent. Software limits and relay markings need independent verification before drawing conclusions about load, effective switching or combined-channel performance. [Public S1 Pro engineering findings](https://github.com/thetechbenders/swuf/blob/shockwave/stable/docs/SWUF/S1-Pro-Engineering-Findings.md#dual-zone-heated-bed)

## Factory thermal protectors

A later owner inspection found one concealed thermal protector associated with each bed zone. One observed component is marked **TB02-BB1D, 140 °C**. The component-family datasheet identifies that model suffix as the normally closed, metal-shell form. The 140 °C opening rating is a separate component marking. The family specifies automatic reclosure after cooling. In a continuing fault, reclosure can allow heating to resume. The installed reset temperature, tolerances, independent series topology, response time at the actual element and protective coverage remain unverified. The rated opening temperature applies to the component. The printer's allowable operating temperature requires separate evidence. [TB02 component-family specification](https://www.temtech.de/uploads/pdf/266-EN-TB02.pdf) · [Public S1 Pro engineering findings](https://github.com/thetechbenders/swuf/blob/shockwave/stable/docs/SWUF/S1-Pro-Engineering-Findings.md#factory-thermal-protection)

The host's target, the reported commanded duty, the MCU output and the actual power at the heater are distinct observations. A zero target or zero duty describes a control request. Electrical interruption and protection performance require physical evidence.

## Power distribution and energy storage

Owner observation identified a supercapacitor assembly with fifteen cells marked 2.7 V and 10 F. FLSUN identifies the energy-storage board as part of its backup and recovery system. The community S1 drawing documents low-voltage routes for the two bed-control signals and a separate mains-loss indication. Coverage of the installed Pro's loads, supply decay, switching behavior and hold-up time remains open. Treat the stored-energy subsystem and heater-power path as separate evidence boundaries. [FLSUN energy-storage board](https://eu.store.flsun3d.com/products/s-series-s1-pro-energy-storage-board) · [Community S1 power and load-cell drawing](https://github.com/Guilouz/FLSUN-S1-Open-Source-Edition/blob/b96ab11279dd8211e1be6afec93ff3f638f1aeae/docs/assets/images/ups_board_schematic.png)

As a conditional illustration, fifteen ideal 10 F cells in series have an equivalent capacitance of about 0.67 F. An assumed 36 V initial voltage gives about 432 J of ideal total stored energy. Usable energy also depends on actual grouping, converter dropout, losses, cell condition and the attached loads. A measured runtime and a defensible shutdown deadline require the installed system's response under load.

## Reading thermal characterization

During the supervised inner-only 60 and 90 °C trials, the outer thermistor warmed while the outer target and reported duty stayed at zero. The combined 60 °C trial brought the two measured temperatures closer together. These are observations of thermal coupling on one machine. The runs began at different bed temperatures, and the figures describe the monitored sensor locations. See [Thermal characterization](../engineering.md#thermal-characterization) for the measured peaks and the observed timer boundary.

Firmware thermistor temperature and a build-surface temperature from a contact probe or infrared instrument represent different measurement paths. Placement, thermal contact, emissivity and sample time all affect comparisons. Report the measurement location and method with the value. Temperature data and commanded duty are useful for comparing response. Actual electrical load, whole-bed uniformity and safe operating limits require separate evidence.
