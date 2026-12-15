# GitHub Pages publication

SWUF uses GitHub Actions to build the eight-page site from the root
[configuration](../../mkdocs.yml) and [site sources](../../site-docs). The
artifact excludes the inherited Klipper manual, legacy MkDocs configuration,
upstream branding and analytics, and the inherited CNAME. Pages activation and
the first deployment require separate owner approval.

## Validation and release workflows

- [Documentation validation](../../.github/workflows/docs-validation.yml)
  runs on ordinary pull requests and checks out the exact head with
  read-only contents access and no persisted credentials. A full Git diff
  skips the expensive validation steps for firmware-only changes. This
  avoids the 300-file limit of GitHub's event path filter. Relevant PRs run
  regressions, strict root and project builds, link, fragment, CSS and
  public-boundary checks, and loopback Chromium checks. No PR job has
  Pages permissions, an environment, or publication credentials.
- [Publish SWUF documentation](../../.github/workflows/docs-publication.yml)
  runs only from a manual dispatch on the built-in repository's
  `shockwave/stable` branch. Its read-only build job checks that the input is a
  full commit SHA in the fetched stable history before switching to that exact
  source. It requires `https://thetechbenders.github.io/swuf/`, validates the
  `/swuf/` site, and compares a second build file-for-file. Its Pages upload
  contains only that validated site. Its separate deployment job has Pages
  and OIDC write permissions, uses the `github-pages` environment, and deploys
  the named artifact from the successful build in the same run. Deployments
  serialize, and a newer dispatch cannot cancel an active deployment.
- The workflows use full commit pins and supported action runtimes. Require
  independent workflow review and passing exact-head CI before activation.
  A Node.js runtime deprecation annotation blocks clean-CI acceptance.

[GitHub Pages publishing sources](https://docs.github.com/en/pages/getting-started-with-github-pages/configuring-a-publishing-source-for-your-github-pages-site)
· [Custom GitHub Pages workflows](https://docs.github.com/en/pages/getting-started-with-github-pages/using-custom-workflows-with-github-pages)

## Findings integration

PR #20 and PR #17 merged into stable. The
[S1 Pro engineering findings](S1-Pro-Engineering-Findings.md) are in the
repository at the preserved blob. The root [Documentation list](../../README.md#documentation)
contains the permanent link. The six citations on
[PR #21](https://github.com/thetechbenders/swuf/pull/21) were verified against
the published GitHub document and section anchors.

| Site source | Findings destination |
| --- | --- |
| `site-docs/hardware/index.md` · boot and storage | [Boot and recovery](S1-Pro-Engineering-Findings.md#boot-and-recovery) |
| `site-docs/hardware/index.md` · firmware lineage | [Factory software provenance](S1-Pro-Engineering-Findings.md#factory-software-provenance) |
| `site-docs/hardware/index.md` · drybox | [Drybox](S1-Pro-Engineering-Findings.md#drybox) |
| `site-docs/hardware/thermal.md` · relay and zones | [Dual-zone heated bed](S1-Pro-Engineering-Findings.md#dual-zone-heated-bed) |
| `site-docs/hardware/thermal.md` · protectors | [Factory thermal protection](S1-Pro-Engineering-Findings.md#factory-thermal-protection) |
| `site-docs/engineering.md` · Project Autopsy | [Findings document](S1-Pro-Engineering-Findings.md) |

Integrate PR #21 before the workflow PR and retarget the workflow PR to
`shockwave/stable` after the citation integration. Select a stable source that
contains both changes for the first deployment.

## Owner activation checklist

1. After the workflow PR passes independent review, exact-head hosted
   validation and integration, obtain approval for Pages configuration and
   first publication. Under **Settings → Pages → Build and deployment →
   Source**, select **GitHub Actions**. Branch-based publication is
   prohibited, including `/docs` on any branch.
2. Under **Settings → Environments**, configure `github-pages` to allow only
   the `shockwave/stable` branch. Require an owner-designated reviewer,
   prevent self-review and disable administrator bypass where supported.
   Arrange an authorized reviewer other than the dispatch actor before
   dispatching. If the required controls cannot be configured, pause
   publication pending an owner decision.
3. Record the approved **full stable SHA** containing the workflow and citation
   changes. Replace `<approved-stable-sha>` and dispatch from stable only.

   ```sh
   gh workflow run docs-publication.yml --repo thetechbenders/swuf \
     --ref shockwave/stable -f source_sha='<approved-stable-sha>'
   ```

4. Open the run in **Actions** and download
   `swuf-pages-receipt-<run-id>-<attempt>`. Verify the receipt's
   `source_sha`, expected site URL and `static_manifest.sha256` against the
   selected revision and downloaded manifest. Confirm the successful build
   uploaded that attempt's `swuf-pages-<run-id>-<attempt>` before approving
   the protected deployment. If a run must be repeated, dispatch a fresh
   run so the build and deployment share one artifact identity.
5. Verify a successful environment deployment in the same run. Check
   [the expected public URL](https://thetechbenders.github.io/swuf/) over
   HTTPS, including navigation, Firmware behavior, Heated bed and power,
   search for “thermal protector”, and loaded assets. Record the run/attempt,
   deployment identity, selected source SHA, manifest digest, URL, time and
   observed verification results. Retain the receipt and manifest with the
   approved deployment record outside Actions before their 90-day retention
   expires.

## Rebuild and rollback

The receipt records the exact commit timestamp used for `SOURCE_DATE_EPOCH`,
the runner image, Python and tool versions, both lock digests, the site URL,
validation outcomes and the static manifest SHA-256. The manifest records each
relative path, byte count and SHA-256. The publication build independently
rebuilds the project site and verifies identical file lists and hashes before
upload. The receipt is retained separately from the short-lived Pages artifact.

For a separately authorized rollback, select the previous accepted stable SHA
and the SHA-256 of its saved `static-manifest.json`. A fresh run reconstructs
the artifact even after the earlier artifact expires. It validates the
rebuild and stops before upload if the saved digest differs.

```sh
gh workflow run docs-publication.yml --repo thetechbenders/swuf \
  --ref shockwave/stable \
  -f source_sha='<previous-accepted-stable-sha>' \
  -f expected_manifest_sha256='<saved-static-manifest-sha256>'
```

If the runner image or tooling has drifted and the digest cannot be reproduced,
pause. Recreate the receipt's environment in an isolated checkout and compare
the manifest before authorizing a new attempt. Apply the same protected
approval, HTTPS checks and evidence retention to the rollback run.

## Toolchain lifecycle

Material for MkDocs provides maintenance through **May 5, 2027**. Review the
support date and migration options before approving publication.
[Material for MkDocs security policy](https://github.com/squidfunk/mkdocs-material/blob/master/SECURITY.md)
