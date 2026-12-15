# Support and known issues

Use the [SWUF issue tracker](https://github.com/thetechbenders/swuf/issues)
for defects in SWUF source or these docs. For an upstream-only defect, consult
the corresponding project's contribution guidance.

| Symptom or gap | What the evidence supports |
| --- | --- |
| Timeout or stale-sample error in a temperature wait | A wait depends on its command path, deadline and sample provenance. Compare the requested command and sensor class with the [firmware reference](firmware.md). Higher cold-start bed targets can approach or exceed the default deadline. See [temperature waits and cold-start evidence](firmware.md#temperature-waits). A displayed temperature alone cannot establish that a new valid sample satisfied the wait. |
| A start, end or cancel macro reports an unknown fan command | The host source and FLSUN macro templates have a shared cooldown contract. Record both identities and whether they were changed together. |
| Drybox readings update but fresh measurement provenance is uncertain | Drybox measurement time, validity, and stale-data behavior remain open. Drybox heating remains held on the evaluated machine. |
| Combined sensor freshness differs from a constituent | The wait logic checks all constituent origins. Target cadence and freshness behavior still need evidence. |
| Physical heat or power state is unclear | Klipper targets and software status describe commanded state. Physical energy, protection, and cutoff need independent evidence. Keep the unit out of service if operation is unsafe and seek qualified support. |

## Reporting a defect

Include the model and board revision when known, exact SWUF commit and
configuration family, the smallest reproduction, expected and actual outcome,
and whether the evidence comes from source inspection, an offline fixture, or a
physical observation. Attach short sanitized excerpts. Remove credentials,
network identifiers, serial numbers and personal details, and omit full active
configurations or firmware dumps.

### Does Ready qualify heating or motion?

Ready demonstrated communication and startup on the documented S1 Pro
profile. Independent cutoff, thermal behavior and fault recovery have their
own [qualification gates](engineering.md).

### Can the inherited OSE guide install SWUF?

Use the guide as OSE historical context. SWUF has no generally qualified
installer or recovery workflow. See the
[compatibility and recovery status](compatibility.md).

### Where is the detailed G-code or configuration manual?

Use [Klipper's upstream manual](https://www.klipper3d.org/Overview.html)
for standard Klipper behavior. Use [firmware behavior](firmware.md) for
SWUF-specific behavior and exact source references.
