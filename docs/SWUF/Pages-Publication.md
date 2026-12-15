# Proposed GitHub Pages publication

Documentation M2 will implement and independently review the workflows.
Pages activation and the first deployment require separate owner approval.

1. Require **GitHub Actions** as the Pages publishing source. Branch-based
   publication is prohibited, including publication from the inherited
   `docs/` hierarchy. Build with the repository's `mkdocs.yml` and
   `site-docs/`. Exclude the inherited manual, upstream site branding,
   analytics and `docs/CNAME` from the artifact.
2. Use a separate **PR validation** workflow on `pull_request`. Build the
   exact PR revision with a pinned Python interpreter and the hash-enforced
   dependency lock. Grant only `contents: read`, with no secrets or
   deployment credentials. Run strict local and project-subpath builds,
   rendered link and resource checks, checker regressions, and a
   public-information scan. Keep previews and fork builds unprivileged.
3. Use a separate **publication** workflow with an initial manual trigger.
   Verify that the exact selected SHA belongs to `shockwave/stable`. The
   build job needs only read access to source. Set `SWUF_DOCS_SITE_URL` to
   `https://thetechbenders.github.io/swuf/` and require the `/swuf/` project
   subpath in the build and validation. Fail the job if the URL is unset
   or misconfigured. Run `check_site.py site --base /swuf/` and verify
   canonical URLs and browser requests at that subpath before passing
   only the validated output to `actions/upload-pages-artifact`.
4. Grant `pages: write` and `id-token: write` only to the deployment job.
   Run `actions/deploy-pages` in the branch-restricted `github-pages`
   environment, apply approved environment protections, and serialize
   deployments. Check routes, search and a representative article over
   HTTPS after publication.
5. Pin all actions to full commit SHAs and use action versions with
   currently supported runner runtimes. Before activation, independently
   review both workflows and require passing CI for the exact candidate.
   Node.js runtime deprecation annotations block clean-CI acceptance.
6. Retain a rebuild record for every successful deployment, including the
   full source SHA, exact CPython and tool versions, runner environment,
   dependency-lock SHA-256, site URL and static file manifest. For rollback,
   select the previous successful SHA from that record, build it in
   isolation with the recorded environment and hash-enforced lock, repeat
   the strict project build and checks, and compare the rebuilt files to
   the recorded manifest before an authorized redeployment. This procedure
   must work after the Pages upload artifact expires.
7. Publish one development documentation stream initially. Add release
   navigation when versioned firmware releases and matching docs exist.
   Any later custom domain requires separate approval, ownership
   verification, DNS and HTTPS checks, and an updated site URL and base-path
   validation.

[GitHub Pages publishing sources](https://docs.github.com/en/pages/getting-started-with-github-pages/configuring-a-publishing-source-for-your-github-pages-site)
· [Custom GitHub Pages workflows](https://docs.github.com/en/pages/getting-started-with-github-pages/using-custom-workflows-with-github-pages)
· [GitHub Pages custom domains](https://docs.github.com/en/pages/configuring-a-custom-domain-for-your-github-pages-site/about-custom-domains-and-github-pages)
· [MkDocs configuration](https://www.mkdocs.org/user-guide/configuration/)

## Findings integration prerequisite

Integrate [the documentation candidate](https://github.com/thetechbenders/swuf/pull/20)
first. Then update [the S1 Pro findings PR](https://github.com/thetechbenders/swuf/pull/17)
against the resulting stable branch. Carry forward the complete findings
document, including its evidence classes, unresolved observations and
references. Resolve the README overlap by adding the findings document to
the new Documentation list. Verify the findings document survived in
full before integrating the updated PR.

Once the findings document exists on stable, replace each draft citation
with the corresponding section of
`https://github.com/thetechbenders/swuf/blob/shockwave/stable/docs/SWUF/S1-Pro-Engineering-Findings.md`.

| Site source | Current citation context | Destination |
| --- | --- | --- |
| `site-docs/hardware/index.md` | Boot and storage | `#boot-and-recovery` |
| `site-docs/hardware/index.md` | Factory firmware lineage | `#factory-software-provenance` |
| `site-docs/hardware/index.md` | Drybox telemetry and control | `#drybox` |
| `site-docs/hardware/thermal.md` | Relay and zone mapping | `#dual-zone-heated-bed` |
| `site-docs/hardware/thermal.md` | Concealed thermal protectors | `#factory-thermal-protection` |
| `site-docs/engineering.md` | Project Autopsy overview | Document root |

Validate all six stable links before publishing.

## Toolchain lifecycle

Material for MkDocs is in maintenance mode through **May 5, 2027**.
Review the security-support date and migration options before approving
publication. The site uses portable Markdown and minimal theme
customization. [Material for MkDocs security policy](https://github.com/squidfunk/mkdocs-material/blob/master/SECURITY.md)
