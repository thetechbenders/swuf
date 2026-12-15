# Contributing and licensing

The [SWUF repository](https://github.com/thetechbenders/swuf) hosts source,
issues and pull requests. A focused contribution should identify its target
revision, explain what changes, and give reproducible, sanitized validation.
Changes intended for upstream Klipper follow the
[Klipper contribution guide](https://www.klipper3d.org/CONTRIBUTING.html).

### Build the documentation locally

From the repository root with CPython 3.12.x and [uv](https://docs.astral.sh/uv/):

```sh
uv venv --python 3.12 .docs-venv
uv pip sync --python .docs-venv/bin/python --require-hashes docs/SWUF/requirements-docs.txt
.docs-venv/bin/mkdocs build --strict
.docs-venv/bin/python docs/SWUF/check_site.py site
```

CPython 3.12.16 and 3.12.3 were verified with the pinned dependencies.
Use a 3.12.x patch release that passes the hash-enforced install and the
validation commands above. The static output is in `site/`. The repository's build guide gives local
preview instructions and a separately authorized GitHub Pages proposal.

## Evidence for technical changes

Separate source inspection, host tests, simulation, target results and physical
observations. Include the exact source revision and applicable configuration
family. Keep experimental candidates distinct from the accepted development
branch. See [support](support.md#reporting-a-defect) for evidence sanitization.

## License and attribution

SWUF continues under the repository's
[GNU GPL v3 license](https://github.com/thetechbenders/swuf/blob/shockwave/stable/COPYING).
Source copyright notices and original attribution remain in the inherited
files and Git history. Credit belongs to Kevin O'Connor and Klipper's
contributors for [Klipper](https://www.klipper3d.org/), and to Guilouz and
contributors for the [FLSUN Klipper fork](https://github.com/Guilouz/Klipper-Flsun-S1)
and [Open Source Edition](https://guilouz.github.io/FLSUN-S1-Open-Source-Edition/home.html)
integration. The upstream [Klipper sponsors page](https://www.klipper3d.org/Sponsors.html)
remains available as part of its documentation.

The public SWUF site uses the project name in text and a stock documentation
theme icon. Upstream Klipper artwork and manuals remain in the repository.
FLSUN names here identify hardware under investigation. SWUF is an independent
project without FLSUN endorsement or certification.
