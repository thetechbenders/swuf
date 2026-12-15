# Shockwave Unified Firmware (SWUF)

**Move fast. (Don't) break things.**

SWUF is an independent Klipper fork focused on reliability and verifiable
firmware behavior for the FLSUN S1 and S1 Pro. It builds on
[Klipper](https://www.klipper3d.org/Overview.html),
[Guilouz's FLSUN Klipper fork](https://github.com/Guilouz/Klipper-Flsun-S1), and
integration work from the [FLSUN S1 Open Source Edition project](https://guilouz.github.io/FLSUN-S1-Open-Source-Edition/home.html).
That project's installation material describes its own scope. SWUF has no
FLSUN affiliation, endorsement or certification.

## Development status

[shockwave/stable](https://github.com/thetechbenders/swuf/tree/shockwave/stable)
is the accepted development branch. It includes bounded temperature waits,
heater admission and cancellation changes, host-managed blower cooldown, and
managed log retention. One S1 Pro passed a supervised cold startup at
[firmware revision `211be03`](https://github.com/thetechbenders/swuf/commit/211be039600c0cb7209012456d953ffc177f65b8)
with its matched configuration and existing MCU firmware. Heated printing
and drybox heating remain on hold for the evaluated machine. SWUF has no
general release or installation recommendation.

Thermal Assist, thermal-aware idle behavior, and Motor Harmonic Compensation
remain experimental or proposed. See the [roadmap](docs/SWUF/Roadmap.md) for
current status and the [changelog](CHANGELOG.md) for integrated changes.

## Documentation

- [SWUF documentation source](site-docs/index.md) · [Build the site locally](docs/SWUF/Documentation.md)
- [Compatibility and recovery](docs/SWUF/Compatibility.md) · [Exact validation record](docs/SWUF/Validation.md)
- [Architecture and matched configuration](docs/SWUF/Architecture.md) · [Primary blower cooldown](docs/SWUF/Compatibility.md#primary-blower-cooldown)
- [S1 Pro engineering findings](docs/SWUF/S1-Pro-Engineering-Findings.md)
- [Contributing](CONTRIBUTING.md) · [Report a SWUF defect](https://github.com/thetechbenders/swuf/issues)

## License and upstream attribution

SWUF retains the [GNU GPL v3 license](COPYING) and upstream authorship.
The inherited [Klipper manual](docs/Overview.md), artwork, and
[upstream sponsor credits](https://www.klipper3d.org/Sponsors.html) remain
available. Credit for FLSUN integration belongs to Guilouz and the OSE
contributors. The new site covers SWUF and links to upstream for generic
Klipper documentation.
