# FLSUN S1 Pro — Engineering findings and documentation gaps

Updated December 10, 2026. SWUF and Project Autopsy.

This is an independent investigation of one S1 Pro and its retained factory firmware (1.0.1.10), together with the SWUF development source. The findings required physical inspection, measurements, source comparison and forensic analysis beyond the accessible FLSUN technical documentation reviewed. Some underlying information is present in published source or community documentation; this is not a claim that FLSUN never published any of it. It is not an exhaustive documentation audit, wiring guide, repair procedure or safety certification. Findings on one machine do not establish applicability to every production revision.

## Dual-zone heated bed

- [x] Identified a TYRSHI SSR-SK10DA dual-channel solid-state relay on the inspected machine. Its markings include 10 A and 24–480 VAC; exact rating allocation and switching characteristics remain unverified.
- [x] Owner inspection associates the inner disc with SSR channel B and thermistor P2 (white harness identifier), and the outer ring with SSR channel A and thermistor P3 (black harness identifier).
- [x] Retained factory configuration identifies separate bed control and sensing interfaces, separate PID loops and the nominal RT 100K 3950 conversion model.
- [x] Retained SWUF configuration uses a nominal 100 ms software PWM period.
- [x] Owner measured individual cold element resistances of approximately 99 Ω inner and 109 Ω outer, with a bed thermistor indicating 25.3 °C. The SSR was excluded according to the owner; quantitative uncertainty was not established.
- [x] Historical owner measurements indicate approximately 118 VAC terminal-to-neutral when the respective zone was energized. These are not measurements across the elements.
- [x] Conditional resistive-load estimates at an assumed 118 VAC across each element are approximately 141 W inner and 128 W outer. Neither these estimates nor cold resistance establishes manufacturer ratings.
- [ ] Exact regional element ratings, actual operating loads, combined loading limits, relay switching characteristics, simultaneous-channel derating and the complete OEM mains schematic remain unresolved.

## Factory thermal protection

- [x] On December 10, owner inspection identified one concealed thermal protector on each heating zone, overturning the earlier hypothesis that no factory protection was present.
- [x] A photographed protector is marked TB02-BB1D and 140 °C; the owner reports one on each zone.
- [x] Component-family literature identifies a bimetallic automatic-reset protector, not a one-shot thermal fuse. Published nominal opening and reset temperatures are approximately 140 °C and 100 °C respectively; exact installed variant applicability and tolerances require confirmation.
- [x] Component-family electrical ratings and agency references were located independently of FLSUN. Published 3 A at 115 VAC and 2 A at 250 VAC ratings are not an installed-system qualification or proof of certification applicability.
- [x] Owner observations support separate series interruption of the heating branches. Exact topology and distinction between neutral and protective earth are not independently established.
- [x] Automatic reset may permit heating to resume after cooling if the underlying fault persists. It is not a latched shutdown.
- [ ] Installed protection effectiveness, thermal coverage, interruption timing, exact variant ratings and restoration of disturbed encapsulation remain unresolved. No OEM-approved encapsulation repair method was located.

## Power distribution and energy storage

- [x] Identified the installed energy-storage board family as CKDZ_CNBV1.3-401316010015.
- [x] Owner observations identify fifteen supercapacitors marked 2.7 V, 10 F, consistent with available board photographs.
- [x] Reconciled two bed-control signal paths and a separate power-loss reporting signal with community drawings and retained factory configuration.
- [x] The community drawing documents low-voltage control paths, not a complete OEM Pro mains protection circuit.
- [x] Identified a separate GYDC2403 converter marked 28–60 V DC input and 24 V output.
- [x] Identified an auxiliary PCB containing a Nuvoton N76E003AT20 MCU, XLSEMI XL7005A regulator, SS110 diode, trimmer and owner-reported current-sensing shunt.
- [x] Replacement-board photographs and community schematics do not establish all installed power-domain dependencies.
- [ ] Exact auxiliary-board function, firmware, UPS-backed load inventory, stored-energy limits and shutdown timing remain unresolved.

## Factory thermal-control behavior

- [x] Retained stock host analysis identifies vendor changes to Klipper heater management.
- [x] A specialized bed maintain-temperature verification branch bypasses the ordinary cumulative-error shutdown path in certain conditions; the normal deficit-oriented logic does not establish upper-temperature protection.
- [x] Static analysis identified deficiencies in target validation, heater-off sequencing, temperature-wait deadlines and host handling of MCU temperature-range shutdown reports.
- [x] Stock M190 behavior can sequence one bed zone's wait before applying another zone's target.
- [x] Queued cancellation does not independently establish a bounded physical shutdown deadline.
- [x] Software-commanded power is not measured electrical load.
- [x] The development machine historically reported bed peaks of 74.2 °C and 70.1 °C following a 60 °C request. Actual cause remains unresolved; this observation is not attributed to the factory firmware without evidence.

## Drybox

- [x] Factory drybox heater control is separate from the ordinary registered Klipper heaters.
- [x] Identified vendor-specific raw-output heater/fan control and Qt-managed temperature regulation and countdown behavior.
- [x] The ordinary heater-manager all-off loop does not inherently include the separately controlled drybox output.
- [x] Identified serial JSON telemetry containing temperature, humidity and weight information.
- [x] Measurement freshness and stale-data rejection remain incompletely established.
- [x] Factory Pro drybox implementation differs from community OSE; findings must not be conflated across the two.
- [x] The owner reports the development machine's drybox heater is disconnected while passive telemetry remains available.
- [ ] Peripheral sensor-controller firmware and complete independent protection architecture remain undocumented in the reviewed material.

## Factory software provenance

- [x] Acquired approximately 15.64 GB of factory eMMC evidence for offline forensic analysis.
- [x] Identified installed stock release 1.0.1.10 and matched the retained OTA archive to the manufacturer distribution.
- [x] Installed state includes older inherited files, factory-reset copies and persisted configuration not reconstructible from the OTA alone.
- [x] Compared more than 150 installed Klipper-related modules against historical upstream, vendor and community source populations.
- [x] Module comparisons support substantial upstream ancestry around June 2022, with subsequent vendor and OTA changes; a unique exact upstream parent was not established.
- [x] Factory Pro, standard S1, community OSE and contemporary upstream Klipper are distinct populations.
- [ ] Complete installed system build provenance and peripheral firmware source remain unavailable.

## Boot and recovery

- [x] Identified Rockchip RV1126 platform, factory partition layout and separate normal/recovery boot images.
- [x] Dedicated eMMC boot regions were empty in the captured image; redundant bootloader structures were identified in the user area.
- [x] Identified removable-media selection in SPL, a separate U-Boot eligibility check and Linux root selection using a partial partition UUID.
- [x] These separate selection stages explain why a boot problem cannot be attributed to a single stage without runtime evidence.
- [x] Identified older retained data outside the current boot payload, consistent with partial in-place updates.
- [x] A factory OTA or partial community filesystem archive is not equivalent to a complete recoverable storage image.
- [ ] Actual cause of intermittent stock-eMMC boot and complete recovery behavior remain unresolved.

## Closed-loop stepper system

- [x] Installed host uses conventional STEP/DIR interfaces for the three delta towers, with additional vendor-specific motor signaling.
- [x] Peripheral closed-loop control is distinct from the Klipper host implementation.
- [x] The captured host does not contain a complete attributable implementation of the peripheral motor-control firmware.
- [ ] Motor-controller schematics, electrical interfaces, encoder characteristics, feedback algorithms, fault timing and recovery semantics remain incompletely documented.
- [ ] Peripheral firmware images, source and development resources remain unavailable.

## Load cells and probing

- [x] Installed host receives a digital probe signal rather than raw force measurements through the identified normal probe interface.
- [x] Identified factory trigger handling, persisted calibration behavior and relationship to manual nozzle reference.
- [x] Static analysis identified a source-level PROBE_ACCURACY call-signature mismatch.
- [x] Identified three physical bed load-cell assemblies and their association with the energy-storage/load-cell board architecture.
- [ ] Analogue frontend, peripheral force-processing algorithms, trigger timing, filtering and fault behavior remain incompletely established.

## Vendor application and motion behavior

- [x] Identified a vendor adaptive pressure-advance helper whose inspected implementation is feed-forward.
- [x] Distinguished vendor application behavior from core upstream Klipper functionality.
- [x] Identified vendor modifications involving thermal management, persistence, virtual SD printing, logs, web interfaces and optical/UI workflows.
- [ ] Complete specifications for several proprietary application features remain unavailable.

## Public references and evidence boundaries

- [FLSUN S1 Pro specifications](https://flsun3d.com/pages/s1-pro)
- [FLSUN S1 Pro component guide](https://wiki.flsun3d.com/en/S1ProIntroductiontotheMainComponent)
- [FLSUN Pro published source](https://github.com/Flsun3d/S1-pro/tree/e8d37cff0248566302400d6d08ed9d78870e3a61/klipper)
- [Community UPS schematic](https://github.com/Guilouz/FLSUN-S1-Open-Source-Edition/blob/b96ab11279dd8211e1be6afec93ff3f638f1aeae/docs/assets/images/ups_board_schematic.png)
- [TB02 component-family datasheet](https://www.temtech.de/uploads/pdf/266-EN-TB02.pdf)
- [SWUF architecture](Architecture.md), [compatibility](Compatibility.md), [validation](Validation.md) and [roadmap](Roadmap.md).

Machine-specific observations are owner-reported; source findings are scoped to the retained inspected revisions. Private raw captures, active configurations, photographs, internal reports and operational identifiers are deliberately excluded. The discovery of factory thermal protectors does not lift the existing heating holds or establish safe operation. No firmware or hardware modification is proposed by this document.

Documentation should be a manufacturer deliverable, not a community archaeological expedition.
