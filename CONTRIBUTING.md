# Contributing to SWUF

For SWUF changes, target `shockwave/stable` unless the relevant pull request
specifies another base. State the exact source revision, affected behavior and
configuration family, and what was verified. Keep evidence sanitized.

- Public documentation site pages live in [site-docs](site-docs). Follow the
  [site build and validation guide](docs/SWUF/Documentation.md). Preserve the
  inherited Klipper manual and its attribution under [docs](docs).
- Use the [inert host tests](test/README.md) where applicable. Keep software
  checks and any separately scoped hardware acceptance distinct.
- Report SWUF defects in the [SWUF issue tracker](https://github.com/thetechbenders/swuf/issues).
  Omit credentials, private identifiers, and full active printer configurations.

SWUF follows the [Klipper contribution guide](docs/CONTRIBUTING.md) for code
style and upstream work. Submit upstream-specific changes through Klipper's
own process. Preserve original notices, authorship and the
[GNU GPL v3 license](COPYING).
