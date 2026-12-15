# SWUF documentation development

The SWUF site sources are in [site-docs](../../site-docs). [mkdocs.yml](../../mkdocs.yml)
defines its navigation and theme. The inherited Klipper manual and its
legacy site tooling remain under [docs](..). The SWUF build takes content
from `site-docs/` and excludes the upstream site's domain, analytics and
assets. The [theme override](../../site-theme/partials/source.html) keeps
the repository link static, so readers need no GitHub API calls for the
header to render.

## Local build

Run from the repository root with CPython 3.12.x and
[uv](https://docs.astral.sh/uv/):

```sh
uv venv --python 3.12 .docs-venv
uv pip sync --python .docs-venv/bin/python --require-hashes docs/SWUF/requirements-docs.txt
.docs-venv/bin/mkdocs build --strict
.docs-venv/bin/python docs/SWUF/check_site.py site
.docs-venv/bin/mkdocs serve --dev-addr 127.0.0.1:8000
```

The verified environments are CPython 3.12.16 for the original M0
implementation and CPython 3.12.3 for the independent M1 review. A 3.12.x
environment is supported when the pinned dependencies install with hash
enforcement and the validation checks pass.

Open the loopback address printed by MkDocs. Strict mode checks Markdown
targets, anchors and navigation membership. The rendered-site check verifies
local HTML destinations, local assets, fragment IDs and the search index.
It also rejects external resources in emitted stylesheets and inline CSS.
Browser request inspection covers runtime loads, including requests from JavaScript.
Run the [checker regression tests](test_check_site.py) with
`.docs-venv/bin/python -m unittest discover -s docs/SWUF -p test_check_site.py`.
In a browser, check the overview, hardware tables, search, keyboard
navigation, and the mobile light/dark controls. Inspect external destinations
separately. Do not include generated site files in source changes.

The input pins MkDocs and Material. The committed lock also pins transitive
packages and records distribution hashes. For an intentional dependency
refresh, review the complete lock diff and rerun the strict build and browser
checks.

```sh
uv pip compile --python-version 3.12 --universal --generate-hashes --no-header \
  --output-file docs/SWUF/requirements-docs.txt docs/SWUF/requirements-docs.in
```

Continuous integration pins CPython 3.12.16 and installs the separate
[hashed Playwright lock](pages/requirements-browser.txt) alongside the
documentation lock. Playwright installs the Chromium headless shell version
associated with its pinned release in a runner-local browser directory.
The [Pages publication guide](Pages-Publication.md) covers workflow review,
activation, release verification and rollback.
