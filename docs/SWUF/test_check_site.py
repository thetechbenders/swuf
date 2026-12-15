"""Regression controls for the rendered-site CSS resource check."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from check_site import verify


class CssResourceTests(unittest.TestCase):
    def setUp(self):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.site = Path(scratch.name)
        self.html = self.site / "index.html"
        self.html.write_text('<link rel="stylesheet" href="site.css">', "utf-8")
        self.css = self.site / "site.css"
        self.css.touch()
        search = self.site / "search"
        search.mkdir()
        (search / "search_index.json").write_text(
            '{"docs": [{"location": ""}]}', "utf-8"
        )

    def test_external_css_resources(self):
        for css, resource in (
            ('@import url("https://fonts.googleapis.com/css2?family=Roboto");',
             "https://fonts.googleapis.com/css2?family=Roboto"),
            ("@IMPORT /* font */ '//cdn.example.invalid/theme.css' screen;",
             "//cdn.example.invalid/theme.css"),
            ("@import url(//cdn.example.invalid/theme.css);",
             "//cdn.example.invalid/theme.css"),
            ('a { background: URL("https://example.invalid/bg.png"); }',
             "https://example.invalid/bg.png"),
            ("@font-face { src: url(https://example.invalid/font.woff2); }",
             "https://example.invalid/font.woff2"),
            (r"a { background: url('\2f\2f example.invalid/bg.png'); }",
             "//example.invalid/bg.png"),
        ):
            with self.subTest(css=css):
                self.css.write_text(css, "utf-8")
                _, errors = verify(self.site, "/")
                self.assertEqual(errors, [f"site.css: external CSS resource {resource}"])

    def test_local_and_inert_css_resources(self):
        self.css.write_text(
            """/* @import 'https://example.invalid/comment.css'; */
            @import 'local.css';
            @import url(/swuf/print.css) print;
            a { background: url(../media/pattern.svg); filter: url(#filter); }
            b { background: url("data:image/svg+xml,%3Csvg%3E"); }
            c::before { content: "url('https://example.invalid/example.png')"; }
            """,
            "utf-8",
        )
        self.html.write_text(
            '<link rel="stylesheet" href="site.css">'
            '<pre><code>@import "https://example.invalid/example.css";</code></pre>'
            '<p style="background: url(media/pattern.svg)">Example</p>',
            "utf-8",
        )
        _, errors = verify(self.site, "/swuf/")
        self.assertEqual(errors, [])

    def test_external_inline_css_resources(self):
        self.html.write_text(
            '<style>@import "//example.invalid/theme.css";</style>'
            '<p style="background: url(https://example.invalid/photo.png)">Hi</p>',
            "utf-8",
        )
        _, errors = verify(self.site, "/")
        self.assertEqual(errors, [
            "index.html: external CSS resource //example.invalid/theme.css",
            "index.html: external CSS resource https://example.invalid/photo.png",
        ])


if __name__ == "__main__":
    unittest.main()
