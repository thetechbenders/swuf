"""Offline controls for publication input, trigger scope and artifact gates."""

from contextlib import chdir
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from ci import (
    SITE_URL,
    STABLE_REF,
    check_checkout,
    check_publication_url,
    documentation_changed,
    git,
    inspect_artifact,
    select_source,
    verify_manifest,
)


class SourceControls(unittest.TestCase):
    def setUp(self):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        scope = chdir(scratch.name)
        scope.__enter__()
        self.addCleanup(scope.__exit__, None, None, None)
        git("-c", "init.templateDir=", "init", "-q")
        git("config", "user.name", "SWUF fixture")
        git("config", "user.email", "fixture@example.invalid")
        self.base = self.commit("base", "README.md")
        self.stable = self.commit("stable", "docs/SWUF/Documentation.md")
        git("update-ref", STABLE_REF, self.stable)

    def commit(self, message, file):
        path = Path(file)
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_text(message, encoding="utf-8")
        git("add", "--", file)
        git("commit", "-qm", message)
        return git("rev-parse", "HEAD")

    def test_valid_stable_revision_and_ancestor(self):
        for source in (self.stable, self.base):
            with self.subTest(source=source):
                select_source(source, "a" * 64)

    def test_invalid_source_values_and_non_stable_commit(self):
        outside = self.commit("unintegrated PR", "site-docs/index.md")
        blob = git("rev-parse", "HEAD:README.md")
        for source in ("", "shockwave/stable", self.stable[:12], "b" * 40,
                       f"{self.stable}; echo unsafe", outside, blob):
            with self.subTest(source=source), self.assertRaises(ValueError):
                select_source(source, "")

    def test_rejects_malformed_rollback_digest(self):
        with self.assertRaisesRegex(ValueError, "manifest SHA-256"):
            select_source(self.stable, "short digest")

    def test_rejects_wrong_or_dirty_checkout(self):
        check_checkout(self.stable)
        with self.assertRaisesRegex(ValueError, "exact requested SHA"):
            check_checkout(self.base)
        Path("untracked").touch()
        with self.assertRaisesRegex(ValueError, "must be clean"):
            check_checkout(self.stable)

    def test_firmware_only_scope_and_workflow_change_in_large_diff(self):
        firmware = self.commit("firmware only", "klippy/example.py")
        self.assertFalse(documentation_changed(self.stable, firmware))
        extra = Path("000-files")
        extra.mkdir()
        for number in range(310):
            (extra / str(number)).write_text("fixture", encoding="utf-8")
        git("add", "--", extra.as_posix())
        git("commit", "-qm", "large upstream change")
        head = self.commit("workflow change", ".github/workflows/docs-validation.yml")
        self.assertTrue(documentation_changed(self.stable, head))


class ArtifactControls(unittest.TestCase):
    def setUp(self):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.site = Path(scratch.name)
        (self.site / "index.html").write_text("<h1>Fixture</h1>", encoding="utf-8")
        (self.site / "404.html").write_text("<h1>404</h1>", encoding="utf-8")

    def test_publication_url_must_match_exact_project_path(self):
        check_publication_url({"SWUF_DOCS_SITE_URL": SITE_URL})
        for value in (None, "https://thetechbenders.github.io/", SITE_URL.rstrip("/")):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "SITE_URL"):
                check_publication_url({"SWUF_DOCS_SITE_URL": value} if value else {})

    def test_manifest_rejects_changed_digest(self):
        first = inspect_artifact(self.site, [""])
        self.assertIn("sha256", first["index.html"])
        (self.site / "index.html").write_text("<h1>Changed</h1>", encoding="utf-8")
        second = inspect_artifact(self.site, [""])
        with self.assertRaisesRegex(ValueError, "differs"):
            verify_manifest(first["index.html"]["sha256"], second["index.html"]["sha256"])

    def test_rejects_inherited_files_and_symlinks(self):
        for name, message in (("CNAME", "inherited"), ("mkdocs.yml", "inherited"),
                              ("overview.html", "unexpected HTML"), (".hidden", "unsupported"),
                              ("printer.cfg", "unsupported artifact file type")):
            with self.subTest(path=name):
                path = self.site / name
                path.touch()
                with self.assertRaisesRegex(ValueError, message):
                    inspect_artifact(self.site, [""])
                path.unlink()
        (self.site / "linked.css").symlink_to("index.html")
        with self.assertRaisesRegex(ValueError, "unsupported"):
            inspect_artifact(self.site, [""])

    def test_rejects_private_and_analytics_references(self):
        for content, category in (
            ("<a href='https://drive.google.com/example'>fixture</a>", "private"),
            ("<script src='https://www.google-analytics.com/example'></script>", "analytics"),
        ):
            with self.subTest(category=category):
                (self.site / "index.html").write_text(content, encoding="utf-8")
                with self.assertRaisesRegex(ValueError, category):
                    inspect_artifact(self.site, [""])


if __name__ == "__main__":
    unittest.main()
