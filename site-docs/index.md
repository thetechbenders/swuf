---
title: Overview
---

<div class="swuf-intro" markdown>

# Shockwave Unified Firmware

SWUF is an independent Klipper fork for FLSUN S1 and S1 Pro development. It
focuses on bounded thermal commands, predictable cancellation, and firmware
behavior that can be checked against a specific revision and machine profile.

[Check compatibility](compatibility.md){ .md-button .md-button--primary }
[Browse source](https://github.com/thetechbenders/swuf){ .md-button }

</div>

!!! warning "Development source and installation status"
    SWUF has no general public release or installation recommendation. The
    documented on-device milestone is one supervised cold startup on an
    S1 Pro with matched configuration. Heated printing and drybox heating
    remain on hold for the evaluated machine.

## Start here

<div class="grid cards" markdown>

-   **[Hardware reference](hardware/index.md)**

    How the host, microcontrollers, closed-loop towers, and sensors fit
    together. Includes the [dual-zone bed evidence](hardware/thermal.md).

-   **[Firmware features](firmware.md)**

    Temperature waits, shutdown sequencing, blower cooldown, and diagnostics
    in the accepted development source.

-   **[Engineering and roadmap](engineering.md)**

    Qualification methods, thermal observations, and separate experimental
    work on Thermal Assist, idle behavior, and motion.

-   **[Support and contributing](support.md)**

    Known issues, recovery considerations, and
    [how to contribute](contribute.md) using sanitized evidence.

</div>

## Where SWUF comes from

[Klipper](https://www.klipper3d.org/Overview.html) provides the host and
microcontroller architecture. SWUF develops from
[Guilouz's FLSUN-specific Klipper fork](https://github.com/Guilouz/Klipper-Flsun-S1)
and inherits integration work from the
[FLSUN S1 Open Source Edition project](https://guilouz.github.io/FLSUN-S1-Open-Source-Edition/home.html).
Each project has its own scope, maintainers, and installation guidance.
See [upstream attribution and licensing](contribute.md#license-and-attribution).
