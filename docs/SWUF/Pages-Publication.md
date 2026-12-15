# Proposed GitHub Pages publication

Publication awaits a separate approval. M0 adds no deploy workflow.

1. Select **GitHub Actions** as the source after approval. Use a static
   project site under the approved host and base path. For the default GitHub
   project URL, set `SWUF_DOCS_SITE_URL` to
   `https://thetechbenders.github.io/swuf/` in the publication job.
   Keep the site at loopback/local defaults while preparing changes.
2. Propose a **PR validation** workflow using the exact checked-out head,
   pinned Python and the hashed dependency lock above. Grant only
   `contents: read`. Run a strict build, the local rendered-site checker and
   a public-information scan. A preview artifact can be attached to the
   workflow without deployment permissions. Avoid privileged PR events and
   keep fork builds separate from publish runs.
3. After approval, use a separate **release-to-Pages workflow** with an
   initial manual trigger. Check that the selected revision belongs to
   `shockwave/stable`, build and validate that exact revision, then pass
   only the static output to `actions/upload-pages-artifact`. Validate the
   project build with `check_site.py site --base /swuf/` for the default
   project URL. Use
   `actions/configure-pages` when required and pin each approved action to
   an immutable commit. Record the source revision and dependency-lock digest
   alongside the retained static artifact.
4. Give only the deployment job `pages: write` and `id-token: write`. Run
   `actions/deploy-pages` in the restricted `github-pages` environment.
   Limit deployments to the approved branch, use any approved environment
   protection, and serialize deployment runs. Check the route, search and
   a representative article over HTTPS after publication.
5. Publish a single development documentation stream initially. Distinguish
   exact historical evidence and draft work in articles. Add release-version
   navigation when versioned firmware releases and their matching docs
   exist. For rollback, retain the previous successful static artifact and
   source SHA, then redeploy its verified bytes or rebuild that SHA with its
   recorded toolchain. Do not overwrite source history.
6. If a custom domain is later approved, verify ownership in GitHub Pages,
   add only the required DNS records, verify HTTPS and redirects, and update
   the canonical site URL. The inherited `docs/CNAME` belongs to Klipper's
   legacy site and is outside the SWUF build.

Material for MkDocs is in maintenance mode through **May 5, 2027**.
Review the security-support date and migration options before approving
publication. M0 retains portable Markdown, navigation and minimal theme
customization. [Material for MkDocs security policy](https://github.com/squidfunk/mkdocs-material/blob/master/SECURITY.md)

[GitHub Pages publishing sources](https://docs.github.com/en/pages/getting-started-with-github-pages/configuring-a-publishing-source-for-your-github-pages-site)
· [GitHub Pages custom domains](https://docs.github.com/en/pages/configuring-a-custom-domain-for-your-github-pages-site/about-custom-domains-and-github-pages)
· [MkDocs configuration](https://www.mkdocs.org/user-guide/configuration/)
